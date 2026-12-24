import { describe, it, expect, vi } from 'vitest';

const { exposeInMainWorld, invoke, on, removeListener } = vi.hoisted(() => ({
  exposeInMainWorld: vi.fn(),
  invoke: vi.fn(async () => ({ ok: true, data: null })),
  on: vi.fn(),
  removeListener: vi.fn(),
}));

vi.mock('electron', () => ({
  contextBridge: { exposeInMainWorld },
  ipcRenderer: { invoke, on, removeListener },
}));

// Import executes the preload module, which calls contextBridge.exposeInMainWorld.
import '../../../src/preload/index';

// Captured here because Vitest clears mock calls before each test.
const exposeCalls = [...exposeInMainWorld.mock.calls] as unknown[][];

describe('preload surface (SEC-04)', () => {
  it('exposes exactly the contract API surface on window.entrezGui', () => {
    expect(exposeCalls).toHaveLength(1);
    expect(exposeCalls[0][0]).toBe('entrezGui');

    const api = exposeCalls[0][1] as Record<string, unknown>;

    // Exact top-level keys from docs/contracts.md section 9.
    expect(Object.keys(api).sort()).toEqual(
      [
        'apiVersion',
        'app',
        'commands',
        'diagnostics',
        'epost',
        'events',
        'export',
        'fetch',
        'free',
        'history',
        'links',
        'parser',
        'search',
        'secrets',
        'settings',
        'summary',
      ].sort(),
    );

    expect(api.apiVersion).toBe(1);

    // No raw Electron/Node primitives exposed.
    const forbidden = ['ipcRenderer', 'process', 'require', 'fs', 'shell', 'child_process', 'invoke', 'send', 'on', 'sendSync'];
    for (const key of forbidden) {
      expect(api).not.toHaveProperty(key);
    }

    // Namespace method existence (contract shape).
    expect(typeof (api.app as Record<string, unknown>).status).toBe('function');

    const settings = api.settings as Record<string, unknown>;
    expect(Object.keys(settings).sort()).toEqual(['exportDocument', 'get', 'importDocument', 'reset', 'update'].sort());
    for (const key of ['get', 'update', 'reset', 'exportDocument', 'importDocument']) {
      expect(typeof settings[key]).toBe('function');
    }

    const secrets = api.secrets as Record<string, unknown>;
    expect(Object.keys(secrets).sort()).toEqual(['clear', 'set', 'status'].sort());
    for (const key of ['status', 'set', 'clear']) {
      expect(typeof secrets[key]).toBe('function');
    }

    const diagnostics = api.diagnostics as Record<string, unknown>;
    expect(Object.keys(diagnostics).sort()).toEqual(['run']);
    expect(typeof diagnostics.run).toBe('function');

    for (const ns of ['search', 'summary', 'fetch', 'links', 'epost'] as const) {
      const obj = api[ns] as Record<string, unknown>;
      expect(Object.keys(obj).sort()).toEqual(['run']);
      expect(typeof obj.run).toBe('function');
    }

    const free = api.free as Record<string, unknown>;
    expect(Object.keys(free).sort()).toEqual(['preview', 'run'].sort());
    expect(typeof free.preview).toBe('function');
    expect(typeof free.run).toBe('function');

    const commands = api.commands as Record<string, unknown>;
    expect(Object.keys(commands).sort()).toEqual(['cancel']);
    expect(typeof commands.cancel).toBe('function');

    const parser = api.parser as Record<string, unknown>;
    expect(Object.keys(parser).sort()).toEqual(['parse']);
    expect(typeof parser.parse).toBe('function');

    const history = api.history as Record<string, unknown>;
    expect(Object.keys(history).sort()).toEqual(
      ['clearLocal', 'delete', 'exportDocument', 'getRaw', 'importDocument', 'list', 'save', 'touch'].sort(),
    );
    for (const key of ['list', 'save', 'delete', 'clearLocal', 'touch', 'getRaw', 'exportDocument', 'importDocument']) {
      expect(typeof history[key]).toBe('function');
    }

    const exportNs = api.export as Record<string, unknown>;
    expect(Object.keys(exportNs).sort()).toEqual(['save']);
    expect(typeof exportNs.save).toBe('function');

    const events = api.events as Record<string, unknown>;
    expect(Object.keys(events).sort()).toEqual(['onHistoryChanged', 'onProgress', 'onSettingsChanged'].sort());
    expect(typeof events.onProgress).toBe('function');
    expect(typeof events.onSettingsChanged).toBe('function');
    expect(typeof events.onHistoryChanged).toBe('function');
  });
});
