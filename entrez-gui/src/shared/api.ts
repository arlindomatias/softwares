// src/shared/api.ts
// The exact preload API surface declared in docs/contracts.md section 9.

import type { IpcRequest, IpcResult, EmptyPayload } from './errors';
import type { Unsubscribe } from './ipc';
import type {
  AppStatus,
  AppSettings,
  SecretStatus,
  DiagnosticsReport,
  CommandCancelPayload,
  CommandProgress,
  SettingsUpdatePayload,
  SecretsSetPayload,
} from './app';
import type {
  SettingsExportDocumentV1,
  SettingsImportPayload,
  HistoryExportDocumentV1,
  HistoryImportPayload,
  ExportPayload,
  ExportResult,
} from './export';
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
} from './domain';
import type {
  FreeCommandPreviewPayload,
  FreeCommandRunPayload,
  FreeCommandPreview,
  FreeCommandRunResult,
} from './free-command';
import type { ParsePayload, ParseResult } from './parser';
import type {
  HistorySavePayload,
  HistoryDeletePayload,
  HistoryTouchPayload,
  HistoryGetRawPayload,
  HistoryListResult,
  HistoryMutationResult,
  HistoryGetRawResult,
  HistoryChangedEvent,
} from './history';

export interface EntrezGuiApi {
  readonly apiVersion: 1;

  app: {
    status(req: IpcRequest<EmptyPayload>): Promise<IpcResult<AppStatus>>;
  };

  settings: {
    get(req: IpcRequest<EmptyPayload>): Promise<IpcResult<AppSettings>>;
    update(req: IpcRequest<SettingsUpdatePayload>): Promise<IpcResult<AppSettings>>;
    reset(req: IpcRequest<EmptyPayload>): Promise<IpcResult<AppSettings>>;
    exportDocument(req: IpcRequest<EmptyPayload>): Promise<IpcResult<SettingsExportDocumentV1>>;
    importDocument(req: IpcRequest<SettingsImportPayload>): Promise<IpcResult<AppSettings>>;
  };

  secrets: {
    status(req: IpcRequest<EmptyPayload>): Promise<IpcResult<SecretStatus>>;
    set(req: IpcRequest<SecretsSetPayload>): Promise<IpcResult<SecretStatus>>;
    clear(req: IpcRequest<EmptyPayload>): Promise<IpcResult<SecretStatus>>;
  };

  diagnostics: {
    run(req: IpcRequest<EmptyPayload>): Promise<IpcResult<DiagnosticsReport>>;
  };

  search: { run(req: IpcRequest<SearchPayload>): Promise<IpcResult<SearchResult>> };
  summary: { run(req: IpcRequest<SummaryPayload>): Promise<IpcResult<SummaryResult>> };
  fetch: { run(req: IpcRequest<FetchPayload>): Promise<IpcResult<FetchResult>> };
  links: { run(req: IpcRequest<LinksPayload>): Promise<IpcResult<LinksResult>> };
  epost: { run(req: IpcRequest<EpostPayload>): Promise<IpcResult<EpostResult>> };

  free: {
    preview(req: IpcRequest<FreeCommandPreviewPayload>): Promise<IpcResult<FreeCommandPreview>>;
    run(req: IpcRequest<FreeCommandRunPayload>): Promise<IpcResult<FreeCommandRunResult>>;
  };

  commands: {
    cancel(req: IpcRequest<CommandCancelPayload>): Promise<IpcResult<{ cancelled: boolean }>>;
  };

  parser: {
    parse(req: IpcRequest<ParsePayload>): Promise<IpcResult<ParseResult>>;
  };

  history: {
    list(req: IpcRequest<EmptyPayload>): Promise<IpcResult<HistoryListResult>>;
    save(req: IpcRequest<HistorySavePayload>): Promise<IpcResult<HistoryMutationResult>>;
    delete(req: IpcRequest<HistoryDeletePayload>): Promise<IpcResult<HistoryMutationResult>>;
    clearLocal(req: IpcRequest<EmptyPayload>): Promise<IpcResult<{ removed: number }>>;
    touch(req: IpcRequest<HistoryTouchPayload>): Promise<IpcResult<HistoryMutationResult>>;
    getRaw(req: IpcRequest<HistoryGetRawPayload>): Promise<IpcResult<HistoryGetRawResult>>;
    exportDocument(req: IpcRequest<EmptyPayload>): Promise<IpcResult<HistoryExportDocumentV1>>;
    importDocument(req: IpcRequest<HistoryImportPayload>): Promise<IpcResult<HistoryListResult>>;
  };

  export: {
    save(req: IpcRequest<ExportPayload>): Promise<IpcResult<ExportResult>>;
  };

  events: {
    onProgress(callback: (event: CommandProgress) => void): Unsubscribe;
    onSettingsChanged(callback: (settings: AppSettings) => void): Unsubscribe;
    onHistoryChanged(callback: (event: HistoryChangedEvent) => void): Unsubscribe;
  };
}

declare global {
  interface Window {
    entrezGui: EntrezGuiApi;
  }
}
