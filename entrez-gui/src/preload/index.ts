// src/preload/index.ts
// Preload bridge: exposes window.entrezGui with exactly the surface declared
// in docs/contracts.md section 9. No raw ipcRenderer/process/require/shell/fs
// is exposed to the renderer.

import { contextBridge, ipcRenderer } from 'electron';
import { IPC_REQUEST_CHANNELS, IPC_EVENT_CHANNELS } from '../shared/ipc';
import type { Unsubscribe } from '../shared/ipc';
import type { IpcRequest, IpcResult, EmptyPayload } from '../shared/errors';
import type { EntrezGuiApi } from '../shared/api';
import type {
  AppStatus,
  AppSettings,
  SecretStatus,
  DiagnosticsReport,
  CommandCancelPayload,
  CommandProgress,
  SettingsUpdatePayload,
  SecretsSetPayload,
} from '../shared/app';
import type {
  SearchPayload,
  SummaryPayload,
  FetchPayload,
  LinksPayload,
  EpostPayload,
  SearchResult,
  SummaryResult,
  FetchResult,
  LinksResult,
  EpostResult,
} from '../shared/domain';
import type {
  FreeCommandPreviewPayload,
  FreeCommandRunPayload,
  FreeCommandPreview,
  FreeCommandRunResult,
} from '../shared/free-command';
import type { ParsePayload, ParseResult } from '../shared/parser';
import type {
  HistorySavePayload,
  HistoryDeletePayload,
  HistoryTouchPayload,
  HistoryGetRawPayload,
  HistoryListResult,
  HistoryMutationResult,
  HistoryGetRawResult,
  HistoryChangedEvent,
} from '../shared/history';
import type {
  ExportPayload,
  ExportResult,
  SettingsExportDocumentV1,
  HistoryExportDocumentV1,
  SettingsImportPayload,
  HistoryImportPayload,
} from '../shared/export';

function invoke<P, T>(channel: string, req: IpcRequest<P>): Promise<IpcResult<T>> {
  return ipcRenderer.invoke(channel, req) as Promise<IpcResult<T>>;
}

function onEventChannel<T>(channel: string, callback: (payload: T) => void): Unsubscribe {
  const listener = (_event: unknown, payload: T): void => {
    callback(payload);
  };
  ipcRenderer.on(channel, listener);
  return () => {
    ipcRenderer.removeListener(channel, listener);
  };
}

const api: EntrezGuiApi = {
  apiVersion: 1,

  app: {
    status: (req: IpcRequest<EmptyPayload>) => invoke<EmptyPayload, AppStatus>(IPC_REQUEST_CHANNELS.APP_STATUS, req),
  },

  settings: {
    get: (req: IpcRequest<EmptyPayload>) => invoke<EmptyPayload, AppSettings>(IPC_REQUEST_CHANNELS.SETTINGS_GET, req),
    update: (req: IpcRequest<SettingsUpdatePayload>) =>
      invoke<SettingsUpdatePayload, AppSettings>(IPC_REQUEST_CHANNELS.SETTINGS_UPDATE, req),
    reset: (req: IpcRequest<EmptyPayload>) => invoke<EmptyPayload, AppSettings>(IPC_REQUEST_CHANNELS.SETTINGS_RESET, req),
    exportDocument: (req: IpcRequest<EmptyPayload>) =>
      invoke<EmptyPayload, SettingsExportDocumentV1>(IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT, req),
    importDocument: (req: IpcRequest<SettingsImportPayload>) =>
      invoke<SettingsImportPayload, AppSettings>(IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT, req),
  },

  secrets: {
    status: (req: IpcRequest<EmptyPayload>) => invoke<EmptyPayload, SecretStatus>(IPC_REQUEST_CHANNELS.SECRETS_STATUS, req),
    set: (req: IpcRequest<SecretsSetPayload>) => invoke<SecretsSetPayload, SecretStatus>(IPC_REQUEST_CHANNELS.SECRETS_SET, req),
    clear: (req: IpcRequest<EmptyPayload>) => invoke<EmptyPayload, SecretStatus>(IPC_REQUEST_CHANNELS.SECRETS_CLEAR, req),
  },

  diagnostics: {
    run: (req: IpcRequest<EmptyPayload>) => invoke<EmptyPayload, DiagnosticsReport>(IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN, req),
  },

  search: {
    run: (req: IpcRequest<SearchPayload>) => invoke<SearchPayload, SearchResult>(IPC_REQUEST_CHANNELS.SEARCH_RUN, req),
  },

  summary: {
    run: (req: IpcRequest<SummaryPayload>) => invoke<SummaryPayload, SummaryResult>(IPC_REQUEST_CHANNELS.SUMMARY_RUN, req),
  },

  fetch: {
    run: (req: IpcRequest<FetchPayload>) => invoke<FetchPayload, FetchResult>(IPC_REQUEST_CHANNELS.FETCH_RUN, req),
  },

  links: {
    run: (req: IpcRequest<LinksPayload>) => invoke<LinksPayload, LinksResult>(IPC_REQUEST_CHANNELS.LINKS_RUN, req),
  },

  epost: {
    run: (req: IpcRequest<EpostPayload>) => invoke<EpostPayload, EpostResult>(IPC_REQUEST_CHANNELS.EPOST_RUN, req),
  },

  free: {
    preview: (req: IpcRequest<FreeCommandPreviewPayload>) =>
      invoke<FreeCommandPreviewPayload, FreeCommandPreview>(IPC_REQUEST_CHANNELS.FREE_PREVIEW, req),
    run: (req: IpcRequest<FreeCommandRunPayload>) =>
      invoke<FreeCommandRunPayload, FreeCommandRunResult>(IPC_REQUEST_CHANNELS.FREE_RUN, req),
  },

  commands: {
    cancel: (req: IpcRequest<CommandCancelPayload>) =>
      invoke<CommandCancelPayload, { cancelled: boolean }>(IPC_REQUEST_CHANNELS.COMMAND_CANCEL, req),
  },

  parser: {
    parse: (req: IpcRequest<ParsePayload>) => invoke<ParsePayload, ParseResult>(IPC_REQUEST_CHANNELS.PARSER_PARSE, req),
  },

  history: {
    list: (req: IpcRequest<EmptyPayload>) => invoke<EmptyPayload, HistoryListResult>(IPC_REQUEST_CHANNELS.HISTORY_LIST, req),
    save: (req: IpcRequest<HistorySavePayload>) =>
      invoke<HistorySavePayload, HistoryMutationResult>(IPC_REQUEST_CHANNELS.HISTORY_SAVE, req),
    delete: (req: IpcRequest<HistoryDeletePayload>) =>
      invoke<HistoryDeletePayload, HistoryMutationResult>(IPC_REQUEST_CHANNELS.HISTORY_DELETE, req),
    clearLocal: (req: IpcRequest<EmptyPayload>) =>
      invoke<EmptyPayload, { removed: number }>(IPC_REQUEST_CHANNELS.HISTORY_CLEAR_LOCAL, req),
    touch: (req: IpcRequest<HistoryTouchPayload>) =>
      invoke<HistoryTouchPayload, HistoryMutationResult>(IPC_REQUEST_CHANNELS.HISTORY_TOUCH, req),
    getRaw: (req: IpcRequest<HistoryGetRawPayload>) =>
      invoke<HistoryGetRawPayload, HistoryGetRawResult>(IPC_REQUEST_CHANNELS.HISTORY_GET_RAW, req),
    exportDocument: (req: IpcRequest<EmptyPayload>) =>
      invoke<EmptyPayload, HistoryExportDocumentV1>(IPC_REQUEST_CHANNELS.HISTORY_EXPORT_DOCUMENT, req),
    importDocument: (req: IpcRequest<HistoryImportPayload>) =>
      invoke<HistoryImportPayload, HistoryListResult>(IPC_REQUEST_CHANNELS.HISTORY_IMPORT_DOCUMENT, req),
  },

  export: {
    save: (req: IpcRequest<ExportPayload>) => invoke<ExportPayload, ExportResult>(IPC_REQUEST_CHANNELS.EXPORT_SAVE, req),
  },

  events: {
    onProgress(callback: (event: CommandProgress) => void): Unsubscribe {
      return onEventChannel<CommandProgress>(IPC_EVENT_CHANNELS.COMMAND_PROGRESS, callback);
    },
    onSettingsChanged(callback: (settings: AppSettings) => void): Unsubscribe {
      return onEventChannel<AppSettings>(IPC_EVENT_CHANNELS.SETTINGS_CHANGED, callback);
    },
    onHistoryChanged(callback: (event: HistoryChangedEvent) => void): Unsubscribe {
      return onEventChannel<HistoryChangedEvent>(IPC_EVENT_CHANNELS.HISTORY_CHANGED, callback);
    },
  },
};

contextBridge.exposeInMainWorld('entrezGui', api);
export {};
