import { test, expect } from 'playwright/test';
import * as fs from 'node:fs';
import * as path from 'node:path';
import {
  REPO_ROOT,
  callApi,
  callApiOk,
  cleanupProfile,
  createProfile,
  findFilesContaining,
  getSaveDialogCalls,
  installFakeTools,
  launchApp,
  navTo,
  readProgressEvents,
  readTextFile,
  startProgressCapture,
  stubSaveDialog,
  view,
  writeSettings,
} from './helpers';

interface SearchRunData {
  requestId: string;
  raw: { stdout: string; stderr: string };
  queryTranslation?: string;
}

interface DiagPreferences {
  contextIsolation?: boolean;
  sandbox?: boolean;
  nodeIntegration?: boolean;
  webSecurity?: boolean;
  allowRunningInsecureContent?: boolean;
  preload?: string;
}

test('SEC-01/02/03/04: hardened BrowserWindow, app protocol navigation lockdown, CSP, and typed preload surface', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { app, page } = session;
    expect(page.url()).toBe('app://entrez-gui/index.html');

    // SEC-01: runtime webPreferences of the live BrowserWindow.
    const prefs = await app.evaluate(({ BrowserWindow }) => {
      const win = BrowserWindow.getAllWindows()[0];
      return win.webContents.getLastWebPreferences() as unknown as Record<string, unknown>;
    });
    const typedPrefs = prefs as DiagPreferences;
    expect(typedPrefs.contextIsolation).toBe(true);
    expect(typedPrefs.sandbox).toBe(true);
    expect(typedPrefs.nodeIntegration).toBe(false);
    expect(typedPrefs.webSecurity).toBe(true);
    expect(typedPrefs.allowRunningInsecureContent).toBe(false);

    // SEC-03: exact production CSP in built HTML and loaded document.
    const expectedCsp =
      "default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; worker-src 'none'; manifest-src 'self'";
    const builtHtml = readTextFile(path.join(REPO_ROOT, 'out/renderer/index.html'));
    expect(builtHtml).toContain(`content="${expectedCsp}"`);
    expect(builtHtml).not.toContain('unsafe-eval');
    expect(builtHtml).not.toContain('unsafe-inline');
    expect(builtHtml).not.toContain('http://');
    expect(builtHtml).not.toContain('https://');
    const runtimeCsp = await page
      .locator('meta[http-equiv="Content-Security-Policy"]')
      .getAttribute('content');
    expect(runtimeCsp).toBe(expectedCsp);

    // SEC-02: new windows are denied and renderer navigation away is blocked.
    const requests: string[] = [];
    page.on('request', (request) => requests.push(request.url()));
    const opened = await page.evaluate(() =>
      window.open('https://example.invalid/should-not-open'),
    );
    expect(opened).toBeNull();
    await page.waitForTimeout(300);
    expect(app.windows()).toHaveLength(1);
    await page.evaluate(() => {
      try {
        window.location.href = 'https://example.invalid/blocked';
      } catch {
        // Navigation may be rejected synchronously as well as via will-navigate.
      }
    });
    await page.waitForTimeout(300);
    expect(page.url()).toBe('app://entrez-gui/index.html');
    await page.evaluate(() => {
      try {
        window.location.href = 'file:///etc/passwd';
      } catch {
        // Same: blocked by will-navigate.
      }
    });
    await page.waitForTimeout(300);
    expect(page.url()).toBe('app://entrez-gui/index.html');
    expect(requests.filter((url) => !url.startsWith('app://entrez-gui/'))).toEqual([]);

    // SEC-04: exact typed preload surface and no Node/Electron globals.
    const surface = await page.evaluate(() => {
      const w = window as unknown as Record<string, unknown>;
      const api = w.entrezGui as Record<string, unknown>;
      const namespaces: Record<string, string[]> = {};
      for (const [key, value] of Object.entries(api)) {
        if (value && typeof value === 'object') {
          namespaces[key] = Object.keys(value as Record<string, unknown>).sort();
        }
      }
      const forbidden = ['require', 'process', 'ipcRenderer', 'fs', 'shell', 'child_process'];
      const forbiddenTypes: Record<string, string> = {};
      for (const name of forbidden) forbiddenTypes[name] = typeof w[name];
      return {
        keys: Object.keys(api).sort(),
        namespaces,
        apiVersion: api.apiVersion,
        forbiddenTypes,
      };
    });
    expect(surface.keys).toEqual(
      [
        'apiVersion',
        'app',
        'settings',
        'secrets',
        'diagnostics',
        'search',
        'summary',
        'fetch',
        'links',
        'epost',
        'free',
        'commands',
        'parser',
        'history',
        'export',
        'events',
      ].sort(),
    );
    expect(surface.apiVersion).toBe(1);
    expect(surface.namespaces.app).toEqual(['status']);
    expect(surface.namespaces.settings).toEqual([
      'exportDocument',
      'get',
      'importDocument',
      'reset',
      'update',
    ]);
    expect(surface.namespaces.secrets).toEqual(['clear', 'set', 'status']);
    expect(surface.namespaces.diagnostics).toEqual(['run']);
    expect(surface.namespaces.search).toEqual(['run']);
    expect(surface.namespaces.summary).toEqual(['run']);
    expect(surface.namespaces.fetch).toEqual(['run']);
    expect(surface.namespaces.links).toEqual(['run']);
    expect(surface.namespaces.epost).toEqual(['run']);
    expect(surface.namespaces.free).toEqual(['preview', 'run']);
    expect(surface.namespaces.commands).toEqual(['cancel']);
    expect(surface.namespaces.parser).toEqual(['parse']);
    expect(surface.namespaces.history).toEqual([
      'clearLocal',
      'delete',
      'exportDocument',
      'getRaw',
      'importDocument',
      'list',
      'save',
      'touch',
    ]);
    expect(surface.namespaces.export).toEqual(['save']);
    expect(surface.namespaces.events).toEqual([
      'onHistoryChanged',
      'onProgress',
      'onSettingsChanged',
    ]);
    for (const name of ['require', 'process', 'ipcRenderer', 'fs', 'shell', 'child_process']) {
      expect(surface.forbiddenTypes[name], name).toBe('undefined');
    }
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SEC-08: sentinel API key and email never appear in UI, IPC results, progress events, errors, exports, or profile files', async () => {
  const sentinelKey = 'SENTINEL_API_KEY_E2E_DO_NOT_LEAK';
  const sentinelEmail = 'SENTINEL_EMAIL_E2E_DO_NOT_LEAK@example.invalid';
  const profile = createProfile();
  installFakeTools(profile, {
    nquire: [
      `printf '<?xml version="1.0" encoding="UTF-8"?>\\n<eSearchResult>\\n<Count>1</Count>\\n<RetMax>1</RetMax>\\n<RetStart>0</RetStart>\\n<IdList><Id>12345</Id></IdList>\\n<QueryTranslation>key=%s email=%s</QueryTranslation>\\n</eSearchResult>\\n' "$NCBI_API_KEY" "$EMAIL"`,
    ].join('\n'),
    // The page summaries come from esummary, so leak the environment there as well.
    esummary: `printf '<DocumentSummarySet>\\n<DocumentSummary>\\n<Id>12345</Id>\\n<Title>key=%s email=%s</Title>\\n</DocumentSummary>\\n</DocumentSummarySet>\\n' "$NCBI_API_KEY" "$EMAIL"`,
  });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { app, page } = session;
    await startProgressCapture(page);

    const status = await callApiOk<Record<string, unknown>>(page, 'secrets.set', {
      apiKey: sentinelKey,
      email: sentinelEmail,
    });
    expect(JSON.stringify(status)).not.toContain(sentinelKey);
    expect(JSON.stringify(status)).not.toContain(sentinelEmail);

    // Successful command via UI: rendered DOM and raw output stay redacted.
    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await searchView.getByRole('heading', { name: 'Result' }).waitFor({ state: 'visible' });
    const bodyText = await page.locator('body').innerText();
    expect(bodyText).not.toContain(sentinelKey);
    expect(bodyText).not.toContain(sentinelEmail);
    expect(bodyText).toContain('[REDACTED_SECRET]');
    const pageHtml = await page.content();
    expect(pageHtml).not.toContain(sentinelKey);
    expect(pageHtml).not.toContain(sentinelEmail);

    // Successful result payload and export.
    const searchResult = await callApiOk<SearchRunData>(page, 'search.run', {
      db: 'pubmed',
      term: 'cancer',
    });
    const searchJson = JSON.stringify(searchResult);
    expect(searchJson).not.toContain(sentinelKey);
    expect(searchJson).not.toContain(sentinelEmail);
    expect(searchResult.raw.stdout).not.toContain(sentinelKey);
    expect(searchResult.raw.stdout).not.toContain(sentinelEmail);

    const exportDir = path.join(profile.root, 'exports');
    fs.mkdirSync(exportDir, { recursive: true });
    const exportPath = path.join(exportDir, 'redacted.txt');
    await stubSaveDialog(app, { canceled: false, filePath: exportPath });
    const exported = await callApiOk<{ path: string; bytesWritten: number }>(page, 'export.save', {
      source: { kind: 'result', resultId: searchResult.requestId },
      format: 'txt',
      defaultFilename: 'redacted',
    });
    expect(exported.path).toBe(exportPath);
    const exportedText = readTextFile(exportPath);
    expect(exportedText).not.toContain(sentinelKey);
    expect(exportedText).not.toContain(sentinelEmail);
    expect(exportedText).toContain('[REDACTED_SECRET]');

    // Failing command: normalized error details also redact the sentinel values.
    installFakeTools(profile, {
      nquire: [
        `printf 'partial key=%s\\n' "$NCBI_API_KEY"`,
        `printf 'stderr email=%s\\n' "$EMAIL" >&2`,
        'exit 1',
      ].join('\n'),
    });
    const failed = await callApi(page, 'search.run', { db: 'pubmed', term: 'cancer' });
    expect(failed.ok).toBe(false);
    if (!failed.ok) {
      expect(failed.error.code).toBe('COMMAND_FAILED');
      const errorJson = JSON.stringify(failed.error);
      expect(errorJson).not.toContain(sentinelKey);
      expect(errorJson).not.toContain(sentinelEmail);
      expect(String(failed.error.details?.partialStdout)).toContain('[REDACTED_SECRET]');
      expect(String(failed.error.details?.partialStderr)).toContain('[REDACTED_SECRET]');
    }

    const progress = await readProgressEvents<Record<string, unknown>>(page);
    expect(progress.length).toBeGreaterThan(0);
    const progressJson = JSON.stringify(progress);
    expect(progressJson).not.toContain(sentinelKey);
    expect(progressJson).not.toContain(sentinelEmail);

    // No file under the isolated profile (settings, history, logs, caches,
    // Chromium storage, or fake tool scripts) contains the sentinel values.
    expect(findFilesContaining(profile.root, sentinelKey)).toEqual([]);
    expect(findFilesContaining(profile.root, sentinelEmail)).toEqual([]);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SEC-11: export writes only the native dialog path, rejects renderer path injection and relative dialog paths, and maps cancellation', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { app, page } = session;
    const search = await callApiOk<SearchRunData>(page, 'search.run', {
      db: 'pubmed',
      term: 'cancer',
    });

    const exportDir = path.join(profile.root, 'exports');
    fs.mkdirSync(exportDir, { recursive: true });
    const target = path.join(exportDir, 'chosen.txt');
    await stubSaveDialog(app, { canceled: false, filePath: target });
    const saved = await callApiOk<{ path: string; bytesWritten: number; cancelled: boolean }>(
      page,
      'export.save',
      {
        source: { kind: 'result', resultId: search.requestId },
        format: 'txt',
        defaultFilename: '../../evil',
      },
    );
    expect(saved.path).toBe(target);
    expect(saved.cancelled).toBe(false);
    expect(saved.bytesWritten).toBe(Buffer.byteLength(search.raw.stdout, 'utf8'));
    expect(readTextFile(target)).toBe(search.raw.stdout);
    const dialogCalls = await getSaveDialogCalls(app);
    expect(dialogCalls).toHaveLength(1);
    expect(dialogCalls[0].defaultPath).toBe('evil.txt');
    expect(dialogCalls[0].defaultPath).not.toContain('..');
    expect(dialogCalls[0].defaultPath).not.toContain('/');

    // A renderer-supplied path field is rejected by strict IPC payload validation.
    const injectedPath = path.join(profile.root, 'injected.txt');
    const injected = await callApi(page, 'export.save', {
      source: { kind: 'result', resultId: search.requestId },
      format: 'txt',
      defaultFilename: 'safe',
      path: injectedPath,
    });
    expect(injected.ok).toBe(false);
    if (!injected.ok) expect(injected.error.code).toBe('VALIDATION_ERROR');
    expect(fs.existsSync(injectedPath)).toBe(false);
    expect(await getSaveDialogCalls(app)).toHaveLength(1);

    // A native dialog returning a relative path is rejected before writing.
    await stubSaveDialog(app, { canceled: false, filePath: 'relative/out.txt' });
    const relative = await callApi(page, 'export.save', {
      source: { kind: 'result', resultId: search.requestId },
      format: 'txt',
      defaultFilename: 'safe',
    });
    expect(relative.ok).toBe(false);
    if (!relative.ok) {
      expect(relative.error.code).toBe('VALIDATION_ERROR');
      expect(relative.error.stage).toBe('export');
    }
    expect(fs.existsSync(path.join(REPO_ROOT, 'relative/out.txt'))).toBe(false);

    // Cancelled dialog maps to EXPORT_CANCELLED.
    await stubSaveDialog(app, { canceled: true });
    const cancelled = await callApi(page, 'export.save', {
      source: { kind: 'result', resultId: search.requestId },
      format: 'txt',
      defaultFilename: 'safe',
    });
    expect(cancelled.ok).toBe(false);
    if (!cancelled.ok) {
      expect(cancelled.error.code).toBe('EXPORT_CANCELLED');
      expect(cancelled.error.retryable).toBe(false);
    }
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});

test('SEC-12: script-like fixture text renders inert as escaped text with no script execution, dialogs, or remote requests', async () => {
  const profile = createProfile();
  const scriptLike = `<script>window.__xss=1;alert('xss')</script><img src="http://127.0.0.1:9/pixel.png" onerror="window.__xss=2">`;
  installFakeTools(profile, {
    // Script-like text arrives both in the query translation and in a title.
    esummary: `cat <<'EOF'
<DocumentSummarySet>
  <DocumentSummary>
    <Id>12345</Id>
    <Title><![CDATA[${scriptLike}]]></Title>
  </DocumentSummary>
</DocumentSummarySet>
EOF`,
    nquire: `cat <<'EOF'
<?xml version="1.0" encoding="UTF-8"?>
<eSearchResult>
  <Count>1</Count>
  <RetMax>1</RetMax>
  <RetStart>0</RetStart>
  <IdList><Id>12345</Id></IdList>
  <QueryTranslation><![CDATA[${scriptLike}]]></QueryTranslation>
</eSearchResult>
EOF`,
  });
  writeSettings(profile, { binaryDirectory: profile.binDir });
  const session = await launchApp(profile);
  try {
    const { page } = session;
    const requests: string[] = [];
    const dialogs: string[] = [];
    page.on('request', (request) => requests.push(request.url()));
    page.on('dialog', async (dialog) => {
      dialogs.push(dialog.message());
      await dialog.dismiss();
    });

    await navTo(page, 'Search');
    const searchView = view(page, 'Search view');
    await searchView.locator('#search-term').fill('cancer');
    await searchView.getByRole('button', { name: 'Run search' }).click();
    await searchView.locator('.query-translation pre').waitFor({ state: 'visible' });

    const translationText = await searchView.locator('.query-translation pre').innerText();
    expect(translationText).toContain('<script>window.__xss=1;alert(\'xss\')</script>');
    expect(translationText).toContain('onerror="window.__xss=2"');

    // The text is present as escaped text, not parsed as markup.
    const html = await searchView.locator('.query-translation pre').evaluate((el) => el.innerHTML);
    expect(html).toContain('&lt;script&gt;');
    expect(html).not.toContain('<script>window.__xss');
    expect(html).not.toContain('<img');
    const scriptCount = await searchView.locator('script').count();
    expect(scriptCount).toBe(0);
    const imgCount = await searchView.locator('.query-translation img').count();
    expect(imgCount).toBe(0);

    // The title cell shows the same text inertly.
    const titleCell = searchView.getByRole('cell', { name: /window\.__xss=1/ });
    await expect(titleCell).toBeVisible();
    expect(await titleCell.evaluate((el) => el.innerHTML)).not.toContain('<img');
    expect(await searchView.locator('table img').count()).toBe(0);
    expect(await searchView.locator('table script').count()).toBe(0);

    await page.waitForTimeout(300);
    const xss = await page.evaluate(() => (window as unknown as { __xss?: unknown }).__xss);
    expect(xss).toBeUndefined();
    expect(dialogs).toEqual([]);
    expect(requests.filter((url) => !url.startsWith('app://entrez-gui/'))).toEqual([]);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});
