// src/main/window.ts
// Hardened BrowserWindow creation per docs/architecture.md section 4.1.
// Security flags live in webPreferences (BrowserWindow constructor options
// do not accept them directly).

import { BrowserWindow } from 'electron';

export const APP_SCHEME_ORIGIN = 'app://entrez-gui';
export const DEV_ORIGIN_PREFIX = 'http://localhost:';

export interface WindowCreationInput {
  preloadPath: string;
  isPackaged: boolean;
}

type BrowserWindowOptions = NonNullable<ConstructorParameters<typeof BrowserWindow>[0]>;
type WebPreferences = NonNullable<BrowserWindowOptions['webPreferences']>;

// Explicit, never-default options. All required security flags are present.
export function getWebPreferences(preloadPath: string, isPackaged: boolean): WebPreferences {
  return {
    contextIsolation: true,
    sandbox: true,
    nodeIntegration: false,
    nodeIntegrationInWorker: false,
    nodeIntegrationInSubFrames: false,
    webSecurity: true,
    allowRunningInsecureContent: false,
    experimentalFeatures: false,
    webviewTag: false,
    preload: preloadPath,
    devTools: !isPackaged,
  };
}

const originOf = (url: string): string | null => {
  try {
    const u = new URL(url);
    if (u.origin && u.origin !== 'null') return u.origin;
    // Non-special schemes (like app://) have opaque origin "null"; fall back to protocol+host.
    return `${u.protocol}//${u.host}`;
  } catch {
    return null;
  }
};

export function createMainWindow(input: WindowCreationInput, allowedOrigins: Set<string>): BrowserWindow {
  const win = new BrowserWindow({
    show: false,
    webPreferences: getWebPreferences(input.preloadPath, input.isPackaged),
  });

  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));

  win.webContents.on('will-navigate', (event, url) => {
    const origin = originOf(url);
    if (!origin || !allowedOrigins.has(origin)) {
      event.preventDefault();
    }
  });

  // On native Wayland a hidden window is never painted, so 'ready-to-show' does
  // not fire. Finishing the page load is the fallback that reveals the window.
  let shown = false;
  const showOnce = (): void => {
    if (shown || win.isDestroyed()) return;
    shown = true;
    win.show();
  };
  win.once('ready-to-show', showOnce);
  win.webContents.on('did-finish-load', showOnce);

  return win;
}
