// src/shared/ipc.ts
// IPC channel constants and event types (docs/contracts.md section 9).

export const IPC_REQUEST_CHANNELS = {
  APP_STATUS: 'app:status',
  SETTINGS_GET: 'settings:get',
  SETTINGS_UPDATE: 'settings:update',
  SETTINGS_RESET: 'settings:reset',
  SETTINGS_EXPORT_DOCUMENT: 'settings:exportDocument',
  SETTINGS_IMPORT_DOCUMENT: 'settings:importDocument',
  SECRETS_STATUS: 'secrets:status',
  SECRETS_SET: 'secrets:set',
  SECRETS_CLEAR: 'secrets:clear',
  DIAGNOSTICS_RUN: 'diagnostics:run',
  SEARCH_RUN: 'search:run',
  SUMMARY_RUN: 'summary:run',
  FETCH_RUN: 'fetch:run',
  LINKS_RUN: 'links:run',
  EPOST_RUN: 'epost:run',
  FREE_PREVIEW: 'free:preview',
  FREE_RUN: 'free:run',
  COMMAND_CANCEL: 'command:cancel',
  PARSER_PARSE: 'parser:parse',
  HISTORY_LIST: 'history:list',
  HISTORY_SAVE: 'history:save',
  HISTORY_DELETE: 'history:delete',
  HISTORY_CLEAR_LOCAL: 'history:clearLocal',
  HISTORY_TOUCH: 'history:touch',
  HISTORY_GET_RAW: 'history:getRaw',
  HISTORY_EXPORT_DOCUMENT: 'history:exportDocument',
  HISTORY_IMPORT_DOCUMENT: 'history:importDocument',
  EXPORT_SAVE: 'export:save',
} as const;

export const IPC_EVENT_CHANNELS = {
  COMMAND_PROGRESS: 'event:command-progress',
  SETTINGS_CHANGED: 'event:settings-changed',
  HISTORY_CHANGED: 'event:history-changed',
} as const;

export type IpcRequestChannel =
  (typeof IPC_REQUEST_CHANNELS)[keyof typeof IPC_REQUEST_CHANNELS];
export type IpcEventChannel =
  (typeof IPC_EVENT_CHANNELS)[keyof typeof IPC_EVENT_CHANNELS];

export interface IpcEvent<T> {
  channel: IpcEventChannel;
  payload: T;
}

export type Unsubscribe = () => void;
