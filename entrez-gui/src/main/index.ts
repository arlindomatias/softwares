// src/main/index.ts
// Bootstrap: app lifecycle, custom app:// protocol (ADR-005), hardened
// BrowserWindow, IPC route installation, and settings loading.

import { app, protocol, ipcMain, safeStorage } from 'electron';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { createRouteTable } from './routes';
import { installIpc, type AllowedSenderInfo } from './ipc';
import { readSettingsFile, defaultSettings } from './services/settingsService';
import { createMemorySecretsBackend, createSafeStorageBackend, type SecretsBackend } from './services/secretsService';
import { registerHandlers } from './handlers';
import { LocalHistoryStore } from '../core/history/localHistoryStore';
import { ResultCache } from '../core/cache/resultCache';
import type { AppSettings } from '../shared/app';
import { APP_SCHEME_ORIGIN, createMainWindow } from './window';
import { installExitCleanup, killTrackedGroupsSync } from '../core/runner/processGroups';

function resolveRendererDir(): string {
  const candidates = [
    path.join(__dirname, '../renderer'),
    path.join(process.cwd(), 'out', 'renderer'),
    path.join(process.cwd(), 'dist', 'renderer'),
  ];
  return candidates.find((c) => fs.existsSync(path.join(c, 'index.html'))) ?? candidates[0];
}

function resolvePreloadPath(): string {
  const candidates = [
    path.join(__dirname, '../preload/index.js'),
    path.join(process.cwd(), 'out', 'preload', 'index.js'),
    path.join(process.cwd(), 'dist', 'preload', 'index.js'),
  ];
  return candidates.find((c) => fs.existsSync(c)) ?? candidates[0];
}

function contentTypeFor(filePath: string): string {
  const ext = path.extname(filePath).toLowerCase();
  if (ext === '.html') return 'text/html; charset=utf-8';
  if (ext === '.js') return 'text/javascript; charset=utf-8';
  if (ext === '.css') return 'text/css; charset=utf-8';
  if (ext === '.json') return 'application/json; charset=utf-8';
  if (ext === '.svg') return 'image/svg+xml';
  if (ext === '.png') return 'image/png';
  return 'application/octet-stream';
}

protocol.registerSchemesAsPrivileged([
  {
    scheme: 'app',
    privileges: { standard: true, secure: true, supportFetchAPI: true, corsEnabled: false },
  },
]);

function registerAppProtocol(): void {
  const rendererDir = resolveRendererDir();
  protocol.handle('app', async (request) => {
    try {
      const url = new URL(request.url);
      if (url.protocol !== 'app:' || url.hostname !== 'entrez-gui') {
        return new Response('Forbidden', { status: 403 });
      }
      const relPath = decodeURIComponent(url.pathname).replace(/^\/+/, '') || 'index.html';
      const resolved = path.normalize(path.join(rendererDir, relPath));
      const normalizedRoot = path.normalize(`${rendererDir}${path.sep}`);
      if (!resolved.startsWith(normalizedRoot)) {
        return new Response('Forbidden', { status: 403 });
      }
      const data = await fs.promises.readFile(resolved);
      return new Response(data, {
        status: 200,
        headers: { 'content-type': contentTypeFor(resolved) },
      });
    } catch {
      return new Response('Not found', { status: 404 });
    }
  });
}

// Stage process groups are detached, so they no longer receive terminal signals and
// may outlive the app. Kill whatever is still running when the app exits, including
// the case of a quit that comes before a run's SIGTERM-to-SIGKILL grace period ends.
installExitCleanup();
app.on('will-quit', () => killTrackedGroupsSync());

async function main(): Promise<void> {
  await app.whenReady();

  const userData = app.getPath('userData');
  let settings: AppSettings = defaultSettings();
  try {
    const file = await readSettingsFile(path.join(userData, 'settings.json'));
    if (file) settings = file.settings;
  } catch {
    settings = defaultSettings();
  }

  registerAppProtocol();

  const routes = createRouteTable();
  const allowedOrigins = new Set<string>([APP_SCHEME_ORIGIN]);
  if (!app.isPackaged && process.env.ELECTRON_RENDERER_URL) {
    try {
      allowedOrigins.add(new URL(process.env.ELECTRON_RENDERER_URL).origin);
    } catch {
      // ignore invalid dev URL
    }
  }

  const win = createMainWindow(
    {
      preloadPath: resolvePreloadPath(),
      isPackaged: app.isPackaged,
    },
    allowedOrigins,
  );

  const devUrl = process.env.ELECTRON_RENDERER_URL;
  const targetUrl = !app.isPackaged && devUrl ? devUrl : `${APP_SCHEME_ORIGIN}/index.html`;
  const allowedSender: AllowedSenderInfo = {
    webContentsId: win.webContents.id,
    url: targetUrl,
  };

  // Secrets backend (ADR-004): encrypted safeStorage when available, else memory-only.
  // Linux weak/plaintext backends (basic_text/unknown) fall back to memory-only.
  let secrets: SecretsBackend;
  try {
    const available = safeStorage.isEncryptionAvailable();
    let weakLinuxBackend = false;
    if (process.platform === 'linux') {
      const getBackend = (safeStorage as unknown as { getSelectedStorageBackend?: () => string }).getSelectedStorageBackend;
      if (typeof getBackend === 'function') {
        const selected = String(getBackend.call(safeStorage) ?? 'unknown');
        weakLinuxBackend = selected === 'basic_text' || selected === 'unknown';
      } else {
        // Conservative: cannot verify strong backend.
        weakLinuxBackend = true;
      }
    }
    if (available && !weakLinuxBackend) {
      secrets = createSafeStorageBackend({ filePath: path.join(userData, 'secrets.bin'), safeStorage });
    } else {
      secrets = createMemorySecretsBackend();
    }
  } catch {
    secrets = createMemorySecretsBackend();
  }

  const historyStore = new LocalHistoryStore({
    dir: path.join(userData, 'history'),
    fs: {
      readFile: async (filePath: string) => { try { return await fs.promises.readFile(filePath, 'utf8'); } catch { return null; } },
      writeFile: async (filePath: string, data: string) => { await fs.promises.mkdir(path.dirname(filePath), { recursive: true }); await fs.promises.writeFile(filePath, data, 'utf8'); },
      deleteFile: async (filePath: string) => { try { await fs.promises.unlink(filePath); } catch { /* ignore missing */ } },
    },
  });
  const resultCache = new ResultCache();

  registerHandlers(routes, {
    getWindow: () => (win.isDestroyed() ? null : win),
    userDataDir: userData,
    settingsPath: path.join(userData, 'settings.json'),
    getSettings: () => settings,
    setSettings: (s) => { settings = s; },
    secrets,
    historyStore,
    resultCache,
  });

  installIpc(ipcMain, { routes, allowedSender });
  await win.loadURL(targetUrl);
}

void main().catch((err) => {
  // Do not log secrets; emit a minimal diagnostic.
  console.error('Fatal startup error', err instanceof Error ? err.message : 'unknown');
  app.exit(1);
});
