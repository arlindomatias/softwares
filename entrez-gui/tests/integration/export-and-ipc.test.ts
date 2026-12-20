import { describe, it, expect, vi, afterEach, beforeEach } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { dialog } from 'electron';
import { registerHandlers } from '../../src/main/handlers';
import { createRouteTable } from '../../src/main/routes';
import { handleMessage, installIpc } from '../../src/main/ipc';
import type { RouteTable } from '../../src/main/ipc';
import { IPC_REQUEST_CHANNELS } from '../../src/shared/ipc';
import { emptyPayloadSchema } from '../../src/shared/schemas';
import type { ProcessRunner } from '../../src/core/runner/types';
import type { ExportResult } from '../../src/shared/export';
import type { IpcResult, NormalizedError } from '../../src/shared/errors';
import { cleanupTmpDirs, loadCoreFixture, loadQaFixture, makeContext, makeRun, makeSecrets, makeTmpDir, req } from './helpers';

vi.mock('electron', () => ({
  dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) },
}));

const idleRunner: ProcessRunner = {
  async run(options) {
    return makeRun(options);
  },
};

const goldenStructured = (() => {
  const stdout =
    '<?xml version="1.0" encoding="UTF-8" ?>\n' +
    '<!DOCTYPE eSearchResult PUBLIC "-//NLM//DTD esearch 20060628//EN" "https://eutils.ncbi.nlm.nih.gov/eutils/dtd/20060628/esearch.dtd">\n' +
    '<eSearchResult><Count>2</Count><RetMax>2</RetMax><RetStart>0</RetStart><QueryKey>1</QueryKey><WebEnv>MCID_nquire_123</WebEnv><IdList>\n' +
    '<Id>12345</Id>\n<Id>67890</Id>\n' +
    '</IdList><TranslationSet/><QueryTranslation>cancer[All Fields]</QueryTranslation></eSearchResult>\n';
  const nquire = [
    'nquire', '-url', 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/', 'esearch.fcgi',
    '-db', 'pubmed', '-term', 'cancer', '-retstart', '0', '-retmax', '20', '-usehistory', 'y',
  ];
  const esummary = ['esummary', '-db', 'pubmed', '-id', '12345,67890'];
  return {
    requestId: 'req_golden_01',
    warnings: [],
    execution: {
      startedAt: '2026-01-01T00:00:00.000Z',
      finishedAt: '2026-01-01T00:00:00.000Z',
      durationMs: 0,
      stageOutcomes: [0, 1].map((index) => ({ index, exitCode: 0, signal: null, killedBy: 'none' })),
      stdoutBytes: Buffer.byteLength(stdout, 'utf8'),
      stderrBytes: 0,
    },
    raw: { stdout, stderr: '', stdoutTruncated: false, stderrTruncated: false },
    preview: {
      display: `${nquire.join(' ')}\n${esummary.join(' ')}`,
      stages: [nquire, esummary].map((argv) => ({
        tool: argv[0],
        displayPath: `~/edirect/${argv[0]}`,
        source: 'configuredDirectory',
        argv,
      })),
      warnings: [],
    },
    db: 'pubmed',
    count: 2,
    retstart: 0,
    retmax: 2,
    ids: ['12345', '67890'],
    records: [
      { uid: '12345', title: 'Example cancer study', authors: ['Smith J', 'Doe A'], year: '2024' },
      { uid: '67890', title: 'Example title 67890', authors: ['Roe B'], year: '2023' },
    ],
    queryTranslation: 'cancer[All Fields]',
    webEnv: 'MCID_nquire_123',
    queryKey: 1,
  };
})();

type SaveDialogMock = {
  mockReset: () => void;
  mockResolvedValue: (value: { canceled: boolean; filePath?: string }) => unknown;
  mockResolvedValueOnce: (value: { canceled: boolean; filePath?: string }) => unknown;
  mock: { calls: unknown[][] };
};
const saveDialog = (): SaveDialogMock => dialog.showSaveDialog as unknown as SaveDialogMock;

describe('export golden files and export safety', () => {
  beforeEach(() => {
    saveDialog().mockReset();
    saveDialog().mockResolvedValue({ canceled: true, filePath: undefined });
  });
  afterEach(() => {
    cleanupTmpDirs();
  });

  it('EXPORT-01: exported txt/xml/csv/tsv/json match golden files exactly', async () => {
    const ctx = makeContext(idleRunner);
    ctx.deps.resultCache.set({
      resultId: 'req_golden_01',
      createdAt: Date.now(),
      bytes: 100,
      stdout: goldenStructured.raw.stdout,
      stderr: '',
      structured: goldenStructured,
    });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const outDir = makeTmpDir('entrez-gui-export-golden-');

    const formats = ['txt', 'xml', 'csv', 'tsv', 'json'] as const;
    for (const format of formats) {
      const target = path.join(outDir, `out.${format}`);
      saveDialog().mockResolvedValueOnce({ canceled: false, filePath: target });
      const result = (await handleMessage(
        IPC_REQUEST_CHANNELS.EXPORT_SAVE,
        req(`req_export_${format}_1`, {
          source: { kind: 'result', resultId: 'req_golden_01' },
          format,
          defaultFilename: '../evil/name',
        }),
        routes,
      )) as IpcResult<ExportResult>;
      expect(result.ok, format).toBe(true);
      if (result.ok) {
        expect(result.data.path).toBe(target);
        expect(result.data.cancelled).toBe(false);
        expect(result.data.bytesWritten).toBe(Buffer.byteLength(loadQaFixture(`export.expected.${format}`), 'utf8'));
      }
      const written = fs.readFileSync(target, 'utf8');
      expect(written).toBe(loadQaFixture(`export.expected.${format}`));
    }
  });

  it('EXPORT-01: search fixture result exported as txt equals the raw XML fixture', async () => {
    const fixture = loadCoreFixture('esearch.history.xml');
    const ctx = makeContext({
      async run(options) {
        return makeRun(options, { stdout: Buffer.from(fixture) });
      },
    });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const searchPayload = { db: 'pubmed', term: 'cancer', useHistory: true };
    const search = (await handleMessage(
      IPC_REQUEST_CHANNELS.SEARCH_RUN,
      req('req_export_srch1', searchPayload),
      routes,
    )) as IpcResult<unknown>;
    expect(search.ok).toBe(true);

    const outDir = makeTmpDir('entrez-gui-export-search-');
    const target = path.join(outDir, 'search.txt');
    saveDialog().mockResolvedValueOnce({ canceled: false, filePath: target });
    const result = (await handleMessage(
      IPC_REQUEST_CHANNELS.EXPORT_SAVE,
      req('req_export_srch2', {
        source: { kind: 'result', resultId: 'req_export_srch1' },
        format: 'txt',
        defaultFilename: 'search',
      }),
      routes,
    )) as IpcResult<ExportResult>;
    expect(result.ok).toBe(true);
    expect(fs.readFileSync(target, 'utf8')).toBe(fixture);
  });

  it('SEC-11/EXPORT-02: default filename is sanitized and only the dialog path is written', async () => {
    const ctx = makeContext(idleRunner);
    ctx.deps.resultCache.set({
      resultId: 'req_safe_01',
      createdAt: Date.now(),
      bytes: 10,
      stdout: 'safe-content',
      stderr: '',
      structured: { rows: [{ id: '1' }] },
    });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const outDir = makeTmpDir('entrez-gui-export-safe-');
    const target = path.join(outDir, 'chosen.txt');
    saveDialog().mockResolvedValueOnce({ canceled: false, filePath: target });
    const result = (await handleMessage(
      IPC_REQUEST_CHANNELS.EXPORT_SAVE,
      req('req_export_safe1', {
        source: { kind: 'result', resultId: 'req_safe_01' },
        format: 'txt',
        defaultFilename: '../../evil/name',
      }),
      routes,
    )) as IpcResult<ExportResult>;
    expect(result.ok).toBe(true);
    expect(fs.readFileSync(target, 'utf8')).toBe('safe-content');
    const calls = saveDialog().mock.calls;
    const options = calls[calls.length - 1][1] as { defaultPath?: string };
    expect(options.defaultPath).toBeDefined();
    expect(options.defaultPath).not.toContain('..');
    expect(options.defaultPath).not.toContain('/');
    expect(options.defaultPath).toContain('name');

    saveDialog().mockResolvedValueOnce({ canceled: false, filePath: 'relative/out.txt' });
    const relative = (await handleMessage(
      IPC_REQUEST_CHANNELS.EXPORT_SAVE,
      req('req_export_rel01', {
        source: { kind: 'result', resultId: 'req_safe_01' },
        format: 'txt',
        defaultFilename: 'x',
      }),
      routes,
    )) as IpcResult<ExportResult>;
    expect(relative.ok).toBe(false);
    if (!relative.ok) expect(relative.error.code).toBe('VALIDATION_ERROR');
  });

  it('EXPORT-02: dialog cancellation returns EXPORT_CANCELLED and missing result returns NOT_FOUND', async () => {
    const ctx = makeContext(idleRunner);
    ctx.deps.resultCache.set({
      resultId: 'req_cancel_01',
      createdAt: Date.now(),
      bytes: 2,
      stdout: 'ok',
      stderr: '',
      structured: { rows: [{ a: 1 }] },
    });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);

    saveDialog().mockResolvedValueOnce({ canceled: true, filePath: undefined });
    const cancelled = (await handleMessage(
      IPC_REQUEST_CHANNELS.EXPORT_SAVE,
      req('req_export_can01', {
        source: { kind: 'result', resultId: 'req_cancel_01' },
        format: 'txt',
        defaultFilename: 'x',
      }),
      routes,
    )) as IpcResult<ExportResult>;
    expect(cancelled.ok).toBe(false);
    if (!cancelled.ok) expect(cancelled.error.code).toBe('EXPORT_CANCELLED');

    const missing = (await handleMessage(
      IPC_REQUEST_CHANNELS.EXPORT_SAVE,
      req('req_export_mis01', {
        source: { kind: 'result', resultId: 'req_missing_01' },
        format: 'txt',
        defaultFilename: 'x',
      }),
      routes,
    )) as IpcResult<ExportResult>;
    expect(missing.ok).toBe(false);
    if (!missing.ok) expect(missing.error.code).toBe('NOT_FOUND');
  });

  it('SEC-08: configured secrets are redacted from exported files', async () => {
    const sentinel = 'SENTINEL_EXPORT_SECRET_123';
    const ctx = makeContext(idleRunner, { secrets: makeSecrets({ apiKey: sentinel }) });
    ctx.deps.resultCache.set({
      resultId: 'req_secret_01',
      createdAt: Date.now(),
      bytes: 50,
      stdout: `before ${sentinel} after`,
      stderr: '',
      structured: { rows: [{ value: sentinel }] },
    });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const outDir = makeTmpDir('entrez-gui-export-secret-');
    for (const format of ['txt', 'json'] as const) {
      const target = path.join(outDir, `secret.${format}`);
      saveDialog().mockResolvedValueOnce({ canceled: false, filePath: target });
      const result = (await handleMessage(
        IPC_REQUEST_CHANNELS.EXPORT_SAVE,
        req(`req_export_${format}_sec`, {
          source: { kind: 'result', resultId: 'req_secret_01' },
          format,
          defaultFilename: 'secret',
        }),
        routes,
      )) as IpcResult<ExportResult>;
      expect(result.ok).toBe(true);
      const content = fs.readFileSync(target, 'utf8');
      expect(content).not.toContain(sentinel);
      expect(content).toContain('[REDACTED_SECRET]');
    }
  });
});

describe('IPC validation integration', () => {
  afterEach(() => {
    cleanupTmpDirs();
  });

  function setupIpc() {
    const handlers = new Map<string, (event: unknown, request: unknown) => Promise<unknown>>();
    const main = {
      handle: (channel: string, fn: (event: unknown, request: unknown) => Promise<unknown>) => {
        handlers.set(channel, fn);
      },
    };
    const spy = vi.fn(async () => ({ status: 'ok' }));
    const routes: RouteTable = new Map();
    routes.set(IPC_REQUEST_CHANNELS.APP_STATUS, {
      channel: IPC_REQUEST_CHANNELS.APP_STATUS,
      schema: emptyPayloadSchema,
      handler: spy,
    });
    installIpc(main, {
      routes,
      allowedSender: { webContentsId: 1, url: 'app://entrez-gui/index.html' },
    });
    return { handlers, spy };
  }

  function eventFor(overrides: { id?: number; frameUrl?: string; senderUrl?: string; mainFrameUrl?: string | null; subframe?: boolean } = {}) {
    const id = overrides.id ?? 1;
    const frameUrl = overrides.frameUrl ?? 'app://entrez-gui/index.html';
    const senderUrl = overrides.senderUrl ?? frameUrl;
    const mainFrame = overrides.mainFrameUrl === null ? null : { url: overrides.mainFrameUrl ?? frameUrl };
    const senderFrame = overrides.subframe ? { url: 'https://evil.example/' } : mainFrame;
    return {
      sender: { id, getURL: () => senderUrl, mainFrame },
      senderFrame,
    };
  }

  it('SEC-05: rejects subframe, foreign webContents, and wrong origin senders without calling handler', async () => {
    const { handlers, spy } = setupIpc();
    const fn = handlers.get(IPC_REQUEST_CHANNELS.APP_STATUS)!;
    const event = { apiVersion: 1, requestId: 'req_ipc_valid01', payload: {} };

    const rejectedEvents = [
      eventFor({ subframe: true }),
      eventFor({ id: 2 }),
      eventFor({ frameUrl: 'https://evil.example/', senderUrl: 'https://evil.example/' }),
      eventFor({ frameUrl: 'app://other-app/index.html', senderUrl: 'app://other-app/index.html' }),
    ];
    for (const ev of rejectedEvents) {
      const res = (await fn(ev, event)) as IpcResult<unknown>;
      expect(res.ok).toBe(false);
      if (!res.ok) {
        expect(res.error.code).toBe('IPC_REJECTED');
        expect(res.error.stage).toBe('ipc');
      }
    }
    expect(spy).not.toHaveBeenCalled();

    const good = (await fn(eventFor(), event)) as IpcResult<unknown>;
    expect(good.ok).toBe(true);
    expect(spy).toHaveBeenCalledTimes(1);
  });

  it('SEC-06: malformed envelopes are rejected before dispatch', async () => {
    const { handlers, spy } = setupIpc();
    const fn = handlers.get(IPC_REQUEST_CHANNELS.APP_STATUS)!;
    const badEnvelopes: unknown[] = [
      { apiVersion: 2, requestId: 'req_bad_env_01', payload: {} },
      { apiVersion: 1, requestId: 'short', payload: {} },
      { apiVersion: 1, requestId: 'req_bad_env_02', payload: {}, extra: true },
      null,
      'not-an-object',
    ];
    for (const envelope of badEnvelopes) {
      const res = (await fn(eventFor(), envelope)) as IpcResult<unknown>;
      expect(res.ok).toBe(false);
      if (!res.ok) expect(res.error.code).toBe('VALIDATION_ERROR');
    }
    expect(spy).not.toHaveBeenCalled();
  });

  it('SEC-06: invalid route payload is rejected before the handler runs', async () => {
    const ctx = makeContext(idleRunner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    let called = false;
    const original = routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!.handler!;
    routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!.handler = async (payload, request) => {
      called = true;
      return original(payload, request);
    };
    const missingTarget = (await handleMessage(
      IPC_REQUEST_CHANNELS.LINKS_RUN,
      req('req_links_bad01', { db: 'pubmed', ids: ['12345'], mode: 'target' }),
      routes,
    )) as IpcResult<unknown>;
    expect(missingTarget.ok).toBe(false);
    if (!missingTarget.ok) expect(missingTarget.error.code).toBe('VALIDATION_ERROR');

    const badFetch = (await handleMessage(
      IPC_REQUEST_CHANNELS.FETCH_RUN,
      req('req_fetch_bad01', { db: 'pubmed', ids: ['1'], format: 'bogus' }),
      routes,
    )) as IpcResult<unknown>;
    expect(badFetch.ok).toBe(false);
    if (!badFetch.ok) expect(badFetch.error.code).toBe('VALIDATION_ERROR');

    const unknownKey = (await handleMessage(
      IPC_REQUEST_CHANNELS.SEARCH_RUN,
      req('req_search_bad1', { db: 'pubmed', term: 'cancer', extra: true }),
      routes,
    )) as IpcResult<unknown>;
    expect(unknownKey.ok).toBe(false);
    if (!unknownKey.ok) expect(unknownKey.error.code).toBe('VALIDATION_ERROR');
    expect(called).toBe(false);
  });

  it('SEC-07: handler failures normalize to safe error shape without stack', async () => {
    const routes: RouteTable = new Map();
    routes.set(IPC_REQUEST_CHANNELS.APP_STATUS, {
      channel: IPC_REQUEST_CHANNELS.APP_STATUS,
      schema: emptyPayloadSchema,
      handler: async () => {
        throw new Error('internal failure');
      },
    });
    const result = (await handleMessage(
      IPC_REQUEST_CHANNELS.APP_STATUS,
      req('req_error_norm01', {}),
      routes,
    )) as IpcResult<unknown>;
    expect(result.ok).toBe(false);
    if (!result.ok) {
      const error = result.error as NormalizedError & { stack?: string };
      expect(error.code).toBe('INTERNAL_ERROR');
      expect(error.stage).toBe('unknown');
      expect(error.retryable).toBe(false);
      expect(error.correlationId).toBe('req_error_norm01');
      expect(error.stack).toBeUndefined();
      expect(error.message).not.toContain(' at ');
    }
  });
});
