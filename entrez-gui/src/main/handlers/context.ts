/**
 * Shared state of one registerHandlers call: the in-flight map, runner, window access,
 * progress events, settings save, history loading, secret redaction and the result cache.
 */
import type { BrowserWindow } from 'electron';
import type { RouteDef, RouteTable } from '../ipc';
import type { IpcRequestChannel } from '../../shared/ipc';
import { IPC_EVENT_CHANNELS } from '../../shared/ipc';
import type { RawOutput } from '../../shared/errors';
import type { AppSettings, CommandProgress } from '../../shared/app';
import { saveSettings } from '../services/settingsService';
import type { SecretsBackend } from '../services/secretsService';
import { createRealRunner } from '../../core/runner/realRunner';
import type { ProcessRunner } from '../../core/runner/types';
import type { ResultCache } from '../../core/cache/resultCache';
import type { LocalHistoryStore } from '../../core/history/localHistoryStore';
import { redactSecretValues, redactSecretValuesDeep } from '../../core/redaction';

export interface HandlerDeps {
  getWindow: () => BrowserWindow | null;
  userDataDir: string;
  settingsPath: string;
  getSettings: () => AppSettings;
  setSettings: (s: AppSettings) => void;
  secrets: SecretsBackend;
  historyStore: LocalHistoryStore;
  resultCache: ResultCache;
  runner?: ProcessRunner;
}

export function nowIso(): string {
  return new Date().toISOString();
}

export function emitEvent(win: BrowserWindow | null, channel: string, payload: unknown): void {
  if (!win || win.isDestroyed()) return;
  win.webContents.send(channel, payload);
}

export function makeProgress(requestId: string, phase: CommandProgress['phase'], message: string): CommandProgress {
  return { requestId, phase, message };
}

/** Everything the handler groups share. One context per registerHandlers call: no module-level state. */
export interface HandlerContext {
  deps: HandlerDeps;
  runner: ProcessRunner;
  inFlight: Map<string, AbortController>;
  getWin: () => BrowserWindow | null;
  emitProgress: (requestId: string, phase: CommandProgress['phase'], message: string) => void;
  saveSettingsAndEmit: (next: AppSettings) => Promise<AppSettings>;
  ensureHistoryLoaded: () => Promise<void>;
  getSecretValuesSafe: () => Promise<string[]>;
  redactText: (text: string) => Promise<string>;
  redactDeep: <T>(value: T) => Promise<T>;
  cacheResult: (requestId: string, raw: RawOutput, structured?: unknown, formatHint?: string) => void;
}

/** Attaches a handler to a channel that routes.ts already registered with its schema. */
export function setHandler(routes: RouteTable, channel: IpcRequestChannel, handler: NonNullable<RouteDef['handler']>): void {
  routes.set(channel, { channel, schema: routes.get(channel)!.schema, handler });
}

export function createHandlerContext(deps: HandlerDeps): HandlerContext {
  const runner = deps.runner ?? createRealRunner();
  const inFlight = new Map<string, AbortController>();

  const getWin = () => deps.getWindow();
  const emitProgress = (requestId: string, phase: CommandProgress['phase'], message: string) => {
    emitEvent(getWin(), IPC_EVENT_CHANNELS.COMMAND_PROGRESS, makeProgress(requestId, phase, message));
  };

  const saveSettingsAndEmit = async (next: AppSettings): Promise<AppSettings> => {
    await saveSettings(deps.settingsPath, next);
    deps.setSettings(next);
    emitEvent(getWin(), IPC_EVENT_CHANNELS.SETTINGS_CHANGED, next);
    return next;
  };

  const ensureHistoryLoaded = async () => {
    const anyDeps = deps as unknown as { _historyLoaded?: boolean };
    if (!anyDeps._historyLoaded) {
      await deps.historyStore.load();
      anyDeps._historyLoaded = true;
    }
  };

  const getSecretValuesSafe = async (): Promise<string[]> => {
    try {
      const v = await deps.secrets.getSecretValues();
      return [v.apiKey, v.email].filter((x): x is string => typeof x === 'string' && x.length > 0);
    } catch {
      return [];
    }
  };

  const redactText = async (text: string): Promise<string> => redactSecretValues(text, await getSecretValuesSafe());
  const redactDeep = async <T>(value: T): Promise<T> => redactSecretValuesDeep(value, await getSecretValuesSafe());

  function cacheResult(requestId: string, raw: RawOutput, structured?: unknown, formatHint?: string): void {
    const stdout = raw.stdout;
    const stderr = raw.stderr;
    deps.resultCache.set({
      resultId: requestId,
      createdAt: Date.now(),
      bytes: Buffer.byteLength(stdout, 'utf8') + Buffer.byteLength(stderr, 'utf8'),
      stdout,
      stderr,
      structured,
      formatHint,
    });
  }

  return { deps, runner, inFlight, getWin, emitProgress, saveSettingsAndEmit, ensureHistoryLoaded, getSecretValuesSafe, redactText, redactDeep, cacheResult };
}
