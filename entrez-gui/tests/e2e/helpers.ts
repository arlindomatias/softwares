// Shared helpers for offline Playwright Electron E2E tests.
// Each test runs against a temporary HOME / XDG_CONFIG_HOME profile and
// temporary fake EDirect scripts installed under the profile home.

import { _electron as electron, type ElectronApplication, type Page } from 'playwright';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

export const REPO_ROOT = path.resolve(__dirname, '..', '..');
export const FIXTURE_LINUX_BIN = path.join(REPO_ROOT, 'tests/fixtures/qa/offline-binaries/linux');
export const CORE_FIXTURES = path.join(REPO_ROOT, 'tests/fixtures/core');
export const QA_FIXTURES = path.join(REPO_ROOT, 'tests/fixtures/qa');

export const TOOLS = ['esearch', 'esummary', 'efetch', 'elink', 'einfo', 'epost', 'xtract', 'nquire'] as const;
export type FakeTool = (typeof TOOLS)[number];

export interface E2EProfile {
  root: string;
  home: string;
  configHome: string;
  userData: string;
  binDir: string;
  callsLog: string;
}

export interface AppSession {
  app: ElectronApplication;
  page: Page;
  profile: E2EProfile;
  close: () => Promise<void>;
}

export interface RecordedCall {
  tool: string;
  args: string[];
}

export interface NormalizedErrorShape {
  code: string;
  message: string;
  stage: string;
  retryable: boolean;
  correlationId: string;
  details?: Record<string, unknown>;
}

export type IpcResponse<T = unknown> =
  | { ok: true; data: T }
  | { ok: false; error: NormalizedErrorShape };

export function createProfile(): E2EProfile {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-e2e-'));
  const home = path.join(root, 'home');
  const configHome = path.join(root, 'config');
  const userData = path.join(configHome, 'entrez-gui');
  const binDir = path.join(home, 'edirect-bin');
  fs.mkdirSync(home, { recursive: true });
  fs.mkdirSync(configHome, { recursive: true });
  fs.mkdirSync(binDir, { recursive: true });
  return { root, home, configHome, userData, binDir, callsLog: path.join(root, 'calls.log') };
}

export function cleanupProfile(profile: E2EProfile): void {
  fs.rmSync(profile.root, { recursive: true, force: true });
}

export function defaultSettings(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    schemaVersion: 1,
    binaryPath: null,
    binaryDirectory: null,
    allowWindowsScriptWrappers: true,
    timeoutMs: 30_000,
    stdoutLimitBytes: 8_388_608,
    stderrLimitBytes: 1_048_576,
    maxRows: 1_000,
    defaultFetchFormat: 'xml',
    theme: 'system',
    locale: 'en',
    ...overrides,
  };
}

export function writeSettings(profile: E2EProfile, overrides: Record<string, unknown> = {}): void {
  writeSettingsDocument(profile, {
    schemaVersion: 1,
    settings: defaultSettings(overrides),
    updatedAt: new Date().toISOString(),
  });
}

export function writeSettingsDocument(profile: E2EProfile, document: unknown): void {
  fs.mkdirSync(profile.userData, { recursive: true });
  fs.writeFileSync(path.join(profile.userData, 'settings.json'), JSON.stringify(document, null, 2), 'utf8');
}

export function readSettingsFile(profile: E2EProfile): {
  schemaVersion: number;
  settings: Record<string, unknown>;
  updatedAt: string;
} {
  return JSON.parse(fs.readFileSync(path.join(profile.userData, 'settings.json'), 'utf8')) as {
    schemaVersion: number;
    settings: Record<string, unknown>;
    updatedAt: string;
  };
}

const shQuote = (value: string): string => `'${value.replace(/'/g, `'\\''`)}'`;

/** File holding the stdin received by the most recent run of a fake tool. */
export function stdinFile(profile: E2EProfile, tool: FakeTool): string {
  return path.join(profile.root, `stdin-${tool}.txt`);
}

// Pipeline stages run concurrently, so each record is appended with one write.
function logPreamble(profile: E2EProfile, tool: string): string {
  return [
    `entry=$(printf 'BEGIN\\nTOOL:%s\\n' '${tool}'; for a in "$@"; do printf '%s\\n' "$a"; done; printf 'END')`,
    `printf '%s\\n' "$entry" >> ${shQuote(profile.callsLog)}`,
  ].join('\n');
}

export function scriptFor(profile: E2EProfile, tool: FakeTool, body: string): string {
  const normalized = body.endsWith('\n') ? body : `${body}\n`;
  return `#!/bin/sh\n${logPreamble(profile, tool)}\n${normalized}`;
}

/**
 * Install the eight fake tools into profile.binDir. Without overrides each
 * script logs its argv then delegates to the repository fixture script.
 * Overrides receive the tool body (without shebang/logging) and are wrapped
 * with the same logging preamble.
 */
export function installFakeTools(
  profile: E2EProfile,
  overrides: Partial<Record<FakeTool, string>> = {},
): void {
  fs.mkdirSync(profile.binDir, { recursive: true });
  for (const tool of TOOLS) {
    const target = path.join(profile.binDir, tool);
    const override = overrides[tool];
    let content: string;
    if (override !== undefined) {
      content = scriptFor(profile, tool, override);
    } else {
      const base = path.join(FIXTURE_LINUX_BIN, tool);
      const consumeStdin = tool === 'xtract' || tool === 'epost' ? '' : `cat > ${shQuote(stdinFile(profile, tool))} 2>/dev/null || true\n`;
      content = scriptFor(profile, tool, `${consumeStdin}exec '${base}' "$@"`);
    }
    fs.writeFileSync(target, content, 'utf8');
    fs.chmodSync(target, 0o755);
  }
}

export function readCalls(profile: E2EProfile): RecordedCall[] {
  if (!fs.existsSync(profile.callsLog)) return [];
  const lines = fs.readFileSync(profile.callsLog, 'utf8').split('\n');
  const calls: RecordedCall[] = [];
  let current: RecordedCall | null = null;
  for (const line of lines) {
    if (line === 'BEGIN') {
      current = { tool: '', args: [] };
      continue;
    }
    if (line === 'END') {
      if (current) calls.push(current);
      current = null;
      continue;
    }
    if (!current) continue;
    if (line.startsWith('TOOL:')) current.tool = line.slice('TOOL:'.length);
    else if (line.length > 0) current.args.push(line);
  }
  return calls;
}

export function clearCalls(profile: E2EProfile): void {
  fs.rmSync(profile.callsLog, { force: true });
}

export function callsFor(profile: E2EProfile, tool: FakeTool): RecordedCall[] {
  return readCalls(profile).filter((call) => call.tool === tool);
}

export function listFilesRecursive(dir: string): string[] {
  if (!fs.existsSync(dir)) return [];
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...listFilesRecursive(full));
    else out.push(full);
  }
  return out;
}

export function findFilesContaining(dir: string, needle: string): string[] {
  return listFilesRecursive(dir).filter((file) => {
    try {
      return fs.readFileSync(file, 'utf8').includes(needle);
    } catch {
      return false;
    }
  });
}

export interface LaunchOptions {
  pathEnv?: string;
}

export async function launchApp(profile: E2EProfile, options: LaunchOptions = {}): Promise<AppSession> {
  const env: Record<string, string> = {};
  for (const [key, value] of Object.entries(process.env)) {
    if (typeof value === 'string') env[key] = value;
  }
  delete env.EDIRECT_HOME;
  delete env.ENTREZ_LIVE_TEST;
  env.HOME = profile.home;
  env.XDG_CONFIG_HOME = profile.configHome;
  env.DISPLAY = process.env.DISPLAY || ':0';
  env.ELECTRON_DISABLE_SECURITY_WARNINGS = 'true';
  // Point common proxy variables at an unreachable local address so no test
  // accidentally reaches the network.
  env.HTTP_PROXY = 'http://127.0.0.1:9';
  env.HTTPS_PROXY = 'http://127.0.0.1:9';
  env.ALL_PROXY = 'http://127.0.0.1:9';
  env.NO_PROXY = '';
  if (options.pathEnv !== undefined) env.PATH = options.pathEnv;

  const app = await electron.launch({
    executablePath: path.join(REPO_ROOT, 'node_modules/electron/dist/electron'),
    args: [REPO_ROOT, '--no-sandbox'],
    env,
    timeout: 30_000,
  });
  const page = await app.firstWindow({ timeout: 30_000 });
  await page.waitForSelector('.app-shell', { timeout: 30_000 });
  return {
    app,
    page,
    profile,
    close: async () => {
      try {
        await app.close();
      } catch {
        // App may already be closed after a test failure.
      }
    },
  };
}

let requestCounter = 0;

export function nextRequestId(prefix = 'req_e2e'): string {
  requestCounter += 1;
  return `${prefix}_${Date.now().toString(36)}_${requestCounter}`;
}

export async function callApi<T = unknown>(
  page: Page,
  apiPath: string,
  payload: unknown = {},
  requestId = nextRequestId(),
): Promise<IpcResponse<T>> {
  const response = await page.evaluate(
    async ({ apiPath: pathArg, payload: payloadArg, requestId: reqId }) => {
      const root = (window as unknown as { entrezGui: Record<string, Record<string, unknown>> }).entrezGui;
      const [namespace, method] = pathArg.split('.');
      const fn = root[namespace]?.[method];
      if (typeof fn !== 'function') throw new Error(`Unknown preload API: ${pathArg}`);
      const result = await (fn as (req: unknown) => Promise<unknown>)({
        apiVersion: 1,
        requestId: reqId,
        payload: payloadArg,
      });
      return JSON.parse(JSON.stringify(result)) as IpcResponse<T>;
    },
    { apiPath, payload, requestId },
  );
  return response;
}

export async function callApiOk<T = unknown>(
  page: Page,
  apiPath: string,
  payload: unknown = {},
  requestId = nextRequestId(),
): Promise<T> {
  const res = await callApi<T>(page, apiPath, payload, requestId);
  if (!res.ok) {
    throw new Error(`API ${apiPath} failed: ${res.error.code}: ${res.error.message}`);
  }
  return res.data;
}

export interface SaveDialogStubResult {
  canceled: boolean;
  filePath?: string;
}

export async function stubSaveDialog(
  app: ElectronApplication,
  result: SaveDialogStubResult,
): Promise<void> {
  await app.evaluate(
    ({ dialog }, cfg) => {
      const store = globalThis as unknown as { __saveDialogCalls?: unknown[] };
      store.__saveDialogCalls = [];
      const mutable = dialog as unknown as {
        showSaveDialog: (...args: unknown[]) => Promise<unknown>;
      };
      mutable.showSaveDialog = async (...args: unknown[]) => {
        store.__saveDialogCalls?.push(args[args.length - 1]);
        return cfg.result;
      };
    },
    { result },
  );
}

export async function getSaveDialogCalls(
  app: ElectronApplication,
): Promise<Array<{ defaultPath?: string; filters?: unknown }>> {
  return app.evaluate(() => {
    const store = globalThis as unknown as { __saveDialogCalls?: unknown[] };
    return (store.__saveDialogCalls ?? []) as Array<{ defaultPath?: string; filters?: unknown }>;
  });
}

export async function startProgressCapture(page: Page): Promise<void> {
  await page.evaluate(() => {
    const w = window as unknown as {
      __e2eProgressEvents?: unknown[];
      entrezGui: {
        events: {
          onProgress: (callback: (event: unknown) => void) => () => void;
        };
      };
    };
    w.__e2eProgressEvents = [];
    w.entrezGui.events.onProgress((event) => {
      w.__e2eProgressEvents?.push(event);
    });
  });
}

export async function readProgressEvents<T = unknown>(page: Page): Promise<T[]> {
  return page.evaluate(() => {
    const w = window as unknown as { __e2eProgressEvents?: unknown[] };
    return (w.__e2eProgressEvents ?? []) as T[];
  });
}

export async function navTo(page: Page, label: string): Promise<void> {
  await page.locator('.app-nav').getByRole('button', { name: label, exact: true }).click();
  await page.locator('section.view:not([hidden])').waitFor({ state: 'visible' });
}

export function view(page: Page, ariaLabel: string) {
  return page.locator(`section[aria-label="${ariaLabel}"]`);
}

export function fixturePath(relativeToCoreOrQa: string): string {
  const direct = path.join(REPO_ROOT, relativeToCoreOrQa);
  if (fs.existsSync(direct)) return direct;
  const core = path.join(CORE_FIXTURES, relativeToCoreOrQa);
  if (fs.existsSync(core)) return core;
  return path.join(QA_FIXTURES, relativeToCoreOrQa);
}

export function readTextFile(filePath: string): string {
  return fs.readFileSync(filePath, 'utf8');
}
