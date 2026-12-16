// tests/unit/renderer/helpers/mockApi.ts
// Typed window.entrezGui mock for renderer component tests. Every method is
// a Vitest mock; unconfigured request methods resolve to a normalized
// failure so forgotten setup surfaces as a visible banner instead of a
// crash. Event methods capture their callbacks so tests can emit
// settings/history/progress events and assert unsubscribe cleanup.

import { vi, type Mock } from 'vitest';
import type { EntrezGuiApi } from '../../../../src/shared/api';

export interface MockApi {
  apiVersion: 1;
  app: { status: Mock };
  settings: {
    get: Mock;
    update: Mock;
    reset: Mock;
    exportDocument: Mock;
    importDocument: Mock;
  };
  secrets: { status: Mock; set: Mock; clear: Mock };
  diagnostics: { run: Mock };
  search: { run: Mock };
  summary: { run: Mock };
  fetch: { run: Mock };
  links: { run: Mock };
  epost: { run: Mock };
  free: { preview: Mock; run: Mock };
  commands: { cancel: Mock };
  parser: { parse: Mock };
  history: {
    list: Mock;
    save: Mock;
    delete: Mock;
    clearLocal: Mock;
    touch: Mock;
    getRaw: Mock;
    exportDocument: Mock;
    importDocument: Mock;
  };
  export: { save: Mock };
  events: { onProgress: Mock; onSettingsChanged: Mock; onHistoryChanged: Mock };
}

function notConfigured(name: string) {
  return {
    ok: false as const,
    error: {
      code: 'INTERNAL_ERROR' as const,
      message: `Mock ${name} was not configured for this test.`,
      stage: 'unknown' as const,
      retryable: false,
      correlationId: 'mock-not-configured',
    },
  };
}

function requestMock(name: string): Mock {
  return vi.fn(async () => notConfigured(name));
}

/** Creates a fresh mock API and installs it as window.entrezGui. */
export function installMockApi(): MockApi {
  const api: MockApi = {
    apiVersion: 1,
    app: { status: requestMock('app.status') },
    settings: {
      get: requestMock('settings.get'),
      update: requestMock('settings.update'),
      reset: requestMock('settings.reset'),
      exportDocument: requestMock('settings.exportDocument'),
      importDocument: requestMock('settings.importDocument'),
    },
    secrets: {
      status: requestMock('secrets.status'),
      set: requestMock('secrets.set'),
      clear: requestMock('secrets.clear'),
    },
    diagnostics: { run: requestMock('diagnostics.run') },
    search: { run: requestMock('search.run') },
    summary: { run: requestMock('summary.run') },
    fetch: { run: requestMock('fetch.run') },
    links: { run: requestMock('links.run') },
    epost: { run: requestMock('epost.run') },
    free: { preview: requestMock('free.preview'), run: requestMock('free.run') },
    commands: { cancel: requestMock('commands.cancel') },
    parser: { parse: requestMock('parser.parse') },
    history: {
      list: requestMock('history.list'),
      save: requestMock('history.save'),
      delete: requestMock('history.delete'),
      clearLocal: requestMock('history.clearLocal'),
      touch: requestMock('history.touch'),
      getRaw: requestMock('history.getRaw'),
      exportDocument: requestMock('history.exportDocument'),
      importDocument: requestMock('history.importDocument'),
    },
    export: { save: requestMock('export.save') },
    events: {
      onProgress: vi.fn(() => vi.fn()),
      onSettingsChanged: vi.fn(() => vi.fn()),
      onHistoryChanged: vi.fn(() => vi.fn()),
    },
  };

  (window as unknown as { entrezGui: EntrezGuiApi }).entrezGui = api as unknown as EntrezGuiApi;
  return api;
}
