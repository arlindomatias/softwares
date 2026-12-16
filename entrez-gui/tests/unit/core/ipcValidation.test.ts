import { describe, it, expect, vi } from 'vitest';
import { parseIpcEnvelope, isAllowedSender, validatePayload } from '../../../src/core/ipc/validate';
import { emptyPayloadSchema, SearchPayloadSchema, SummaryPayloadSchema, FetchPayloadSchema, LinksPayloadSchema } from '../../../src/shared/schemas';
import { installIpc } from '../../../src/main/ipc';
import { IPC_REQUEST_CHANNELS } from '../../../src/shared/ipc';
import type { RouteTable } from '../../../src/main/ipc';

describe('parseIpcEnvelope', () => {
  it('accepts a valid envelope', () => {
    const res = parseIpcEnvelope({ apiVersion: 1, requestId: 'req_12345678', payload: {} });
    expect(res.ok).toBe(true);
  });

  it('rejects missing fields', () => {
    expect(parseIpcEnvelope({ apiVersion: 1 }).ok).toBe(false);
  });

  it('rejects wrong version', () => {
    expect(parseIpcEnvelope({ apiVersion: 2, requestId: 'req_12345678', payload: {} }).ok).toBe(false);
  });
});

describe('isAllowedSender', () => {
  it('accepts matching main frame, webContentsId, and origin', () => {
    const ok = isAllowedSender(
      { webContentsId: 1, url: 'app://entrez-gui/index.html', isMainFrame: true },
      { webContentsId: 1, allowedOrigins: ['app://entrez-gui'] },
    );
    expect(ok).toBe(true);
  });

  it('rejects a subframe (isMainFrame false)', () => {
    const ok = isAllowedSender(
      { webContentsId: 1, url: 'app://entrez-gui/index.html', isMainFrame: false },
      { webContentsId: 1, allowedOrigins: ['app://entrez-gui'] },
    );
    expect(ok).toBe(false);
  });

  it('rejects when main-frame flag is missing', () => {
    const ok = isAllowedSender(
      { webContentsId: 1, url: 'app://entrez-gui/index.html' },
      { webContentsId: 1, allowedOrigins: ['app://entrez-gui'] },
    );
    expect(ok).toBe(false);
  });

  it('rejects wrong webContentsId', () => {
    const ok = isAllowedSender(
      { webContentsId: 2, url: 'app://entrez-gui/index.html', isMainFrame: true },
      { webContentsId: 1, allowedOrigins: ['app://entrez-gui'] },
    );
    expect(ok).toBe(false);
  });

  it('rejects wrong https origin', () => {
    const ok = isAllowedSender(
      { webContentsId: 1, url: 'https://evil.example/', isMainFrame: true },
      { webContentsId: 1, allowedOrigins: ['app://entrez-gui'] },
    );
    expect(ok).toBe(false);
  });

  it('rejects wrong app:// origin', () => {
    const ok = isAllowedSender(
      { webContentsId: 1, url: 'app://other-app/index.html', isMainFrame: true },
      { webContentsId: 1, allowedOrigins: ['app://entrez-gui'] },
    );
    expect(ok).toBe(false);
  });

  it('rejects null frame', () => {
    expect(isAllowedSender(null, { webContentsId: 1, allowedOrigins: ['app://entrez-gui'] })).toBe(false);
  });
});

describe('validatePayload', () => {
  it('accepts valid empty payload', () => {
    const res = validatePayload(emptyPayloadSchema, {});
    expect(res.ok).toBe(true);
  });

  it('rejects unknown keys', () => {
    const res = validatePayload(emptyPayloadSchema, { extra: true });
    expect(res.ok).toBe(false);
  });

  it('rejects invalid search payload', () => {
    const res = validatePayload(SearchPayloadSchema, { db: 'pubmed' });
    expect(res.ok).toBe(false);
  });
});

describe('installIpc sender validation', () => {
  function setup() {
    const handlers = new Map<string, (event: unknown, request: unknown) => Promise<unknown>>();
    const main = {
      handle: (channel: string, fn: (event: unknown, request: unknown) => Promise<unknown>) => {
        handlers.set(channel, fn);
      },
    };
    const handler = vi.fn(async () => ({ result: 'ok' }));
    const routes: RouteTable = new Map();
    routes.set(IPC_REQUEST_CHANNELS.APP_STATUS, {
      channel: IPC_REQUEST_CHANNELS.APP_STATUS,
      schema: emptyPayloadSchema,
      handler,
    });
    installIpc(main, {
      routes,
      allowedSender: { webContentsId: 1, url: 'app://entrez-gui/index.html' },
    });
    return { handlers, handler };
  }

  it('rejects a subframe event and does not call the handler', async () => {
    const { handlers, handler } = setup();
    const fn = handlers.get(IPC_REQUEST_CHANNELS.APP_STATUS);
    expect(fn).toBeDefined();

    const mainFrame = { url: 'app://entrez-gui/index.html' };
    const subFrame = { url: 'https://evil.example/' };
    const event = {
      sender: { id: 1, getURL: () => 'app://entrez-gui/index.html', mainFrame },
      senderFrame: subFrame,
    };

    const res = await fn!(event, { apiVersion: 1, requestId: 'req_12345678', payload: {} });
    expect(res).toEqual({
      ok: false,
      error: {
        code: 'IPC_REJECTED',
        message: 'sender is not the owned main frame',
        stage: 'ipc',
        retryable: false,
        correlationId: 'unknown',
      },
    });
    expect(handler).not.toHaveBeenCalled();
  });

  it('rejects when senderFrame is missing', async () => {
    const { handlers, handler } = setup();
    const fn = handlers.get(IPC_REQUEST_CHANNELS.APP_STATUS)!;
    const event = {
      sender: { id: 1, getURL: () => 'app://entrez-gui/index.html', mainFrame: { url: 'app://entrez-gui/index.html' } },
      // senderFrame omitted
    };
    const res = (await fn(event, { apiVersion: 1, requestId: 'req_12345678', payload: {} })) as { ok: boolean; error: { code: string } };
    expect(res.ok).toBe(false);
    expect(res.error.code).toBe('IPC_REJECTED');
    expect(handler).not.toHaveBeenCalled();
  });

  it('accepts a matching main-frame event and dispatches to handler', async () => {
    const { handlers, handler } = setup();
    const fn = handlers.get(IPC_REQUEST_CHANNELS.APP_STATUS)!;
    const mainFrame = { url: 'app://entrez-gui/index.html' };
    const event = {
      sender: { id: 1, getURL: () => 'app://entrez-gui/index.html', mainFrame },
      senderFrame: mainFrame,
    };
    const res = (await fn(event, { apiVersion: 1, requestId: 'req_12345678', payload: {} })) as { ok: boolean; data: unknown };
    expect(res.ok).toBe(true);
    expect(handler).toHaveBeenCalledTimes(1);
  });
});

describe('schema validation gaps', () => {
  it('rejects esummary payload missing both ids and history', () => {
    const res = validatePayload(SummaryPayloadSchema, { db: 'pubmed' });
    expect(res.ok).toBe(false);
  });

  it('rejects fetch payload with unknown format', () => {
    const res = validatePayload(FetchPayloadSchema, { db: 'pubmed', ids: ['1'], format: 'bogus' });
    expect(res.ok).toBe(false);
  });

  it('rejects links payload mode=target missing targetDb', () => {
    const res = validatePayload(LinksPayloadSchema, { db: 'pubmed', ids: ['1'], mode: 'target' });
    expect(res.ok).toBe(false);
  });

  it('accepts links payload mode=target with targetDb', () => {
    const res = validatePayload(LinksPayloadSchema, { db: 'pubmed', ids: ['1'], mode: 'target', targetDb: 'pmc' });
    expect(res.ok).toBe(true);
  });
});
