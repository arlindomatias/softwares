import { describe, it, expect, vi, beforeEach } from 'vitest';

const { setWindowOpenHandler, on, once, show, constructorCalls } = vi.hoisted(() => ({
  setWindowOpenHandler: vi.fn(),
  on: vi.fn(),
  once: vi.fn(),
  show: vi.fn(),
  constructorCalls: [] as Array<Record<string, unknown>>,
}));

vi.mock('electron', () => {
  return {
    BrowserWindow: class MockBrowserWindow {
      public webContents = {
        setWindowOpenHandler,
        on,
      };

      public show = show;
      public once = once;

      public constructor(options: Record<string, unknown>) {
        constructorCalls.push(options);
      }
    },
  };
});

import { createMainWindow, getWebPreferences } from '../../../src/main/window';

describe('window security (SEC-01/02)', () => {
  beforeEach(() => {
    setWindowOpenHandler.mockClear();
    on.mockClear();
    once.mockClear();
    show.mockClear();
    constructorCalls.length = 0;
  });

  it('createMainWindow passes hardened webPreferences and window options', () => {
    createMainWindow(
      { preloadPath: '/tmp/preload.js', isPackaged: true },
      new Set(['app://entrez-gui']),
    );

    expect(constructorCalls).toHaveLength(1);
    const options = constructorCalls[0] as {
      show: boolean;
      webPreferences: Record<string, unknown>;
    };

    expect(options.show).toBe(false);
    expect(options.webPreferences).toEqual({
      contextIsolation: true,
      sandbox: true,
      nodeIntegration: false,
      nodeIntegrationInWorker: false,
      nodeIntegrationInSubFrames: false,
      webSecurity: true,
      allowRunningInsecureContent: false,
      experimentalFeatures: false,
      webviewTag: false,
      preload: '/tmp/preload.js',
      devTools: false,
    });
  });

  it('sets devTools true when unpackaged and false when packaged', () => {
    expect(getWebPreferences('/tmp/preload.js', false).devTools).toBe(true);
    expect(getWebPreferences('/tmp/preload.js', true).devTools).toBe(false);
  });

  it('denies window open', () => {
    createMainWindow(
      { preloadPath: '/tmp/preload.js', isPackaged: true },
      new Set(['app://entrez-gui']),
    );

    expect(setWindowOpenHandler).toHaveBeenCalledTimes(1);
    const handler = setWindowOpenHandler.mock.calls[0][0] as (details: { url: string }) => { action: string };
    expect(handler({ url: 'https://evil.example' })).toEqual({ action: 'deny' });
  });

  it('denies external navigation and allows the app origin (including app:// normalization)', () => {
    createMainWindow(
      { preloadPath: '/tmp/preload.js', isPackaged: true },
      new Set(['app://entrez-gui']),
    );

    const willNavigateCall = on.mock.calls.find((c: unknown[]) => c[0] === 'will-navigate');
    expect(willNavigateCall).toBeDefined();
    const willNavigate = willNavigateCall![1] as (event: { preventDefault: () => void }, url: string) => void;

    const externalEvent = { preventDefault: vi.fn() };
    willNavigate(externalEvent, 'https://evil.example/path');
    expect(externalEvent.preventDefault).toHaveBeenCalledTimes(1);

    const appEvent = { preventDefault: vi.fn() };
    willNavigate(appEvent, 'app://entrez-gui/index.html');
    expect(appEvent.preventDefault).not.toHaveBeenCalled();

    const malformedEvent = { preventDefault: vi.fn() };
    willNavigate(malformedEvent, 'not-a-url');
    expect(malformedEvent.preventDefault).toHaveBeenCalledTimes(1);
  });

  it('shows window only on ready-to-show', () => {
    const win = createMainWindow(
      { preloadPath: '/tmp/preload.js', isPackaged: true },
      new Set(['app://entrez-gui']),
    );

    const readyCall = once.mock.calls.find((c: unknown[]) => c[0] === 'ready-to-show');
    expect(readyCall).toBeDefined();
    expect(show).not.toHaveBeenCalled();
    const readyHandler = readyCall![1] as () => void;
    readyHandler();
    expect((win as unknown as { show: ReturnType<typeof vi.fn> }).show).toHaveBeenCalledTimes(1);
  });
});
