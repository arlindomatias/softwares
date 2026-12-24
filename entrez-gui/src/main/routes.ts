// src/main/routes.ts
// Builds the IPC route table: per-channel strict Zod schemas.
// Domain command routes (search, summary, fetch, links, epost, free, parser,
// command cancel, export:save) are Stage 2 stubs: they are registered with
// their schemas but no handler, so the pipeline fails closed with NOT_FOUND.

import type { RouteDef, RouteTable } from './ipc';
import { IPC_REQUEST_CHANNELS } from '../shared/ipc';
import {
  emptyPayloadSchema,
  SearchPayloadSchema,
  SummaryPayloadSchema,
  FetchPayloadSchema,
  LinksPayloadSchema,
  EpostPayloadSchema,
  FreeCommandPreviewPayloadSchema,
  FreeCommandRunPayloadSchema,
  ParsePayloadSchema,
  CommandCancelPayloadSchema,
  SettingsUpdatePayloadSchema,
  SettingsImportPayloadSchema,
  SecretsSetPayloadSchema,
  HistorySavePayloadSchema,
  HistoryIdPayloadSchema,
  HistoryImportPayloadSchema,
  ExportPayloadSchema,
} from '../shared/schemas';

export function createRouteTable(): RouteTable {
  const routes: RouteTable = new Map();
  const add = (channel: RouteDef['channel'], schema: RouteDef['schema']) => {
    routes.set(channel, { channel, schema });
  };

  add(IPC_REQUEST_CHANNELS.APP_STATUS, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SETTINGS_GET, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SETTINGS_UPDATE, SettingsUpdatePayloadSchema);
  add(IPC_REQUEST_CHANNELS.SETTINGS_RESET, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT, SettingsImportPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SECRETS_STATUS, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SECRETS_SET, SecretsSetPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SECRETS_CLEAR, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SEARCH_RUN, SearchPayloadSchema);
  add(IPC_REQUEST_CHANNELS.SUMMARY_RUN, SummaryPayloadSchema);
  add(IPC_REQUEST_CHANNELS.FETCH_RUN, FetchPayloadSchema);
  add(IPC_REQUEST_CHANNELS.LINKS_RUN, LinksPayloadSchema);
  add(IPC_REQUEST_CHANNELS.EPOST_RUN, EpostPayloadSchema);
  add(IPC_REQUEST_CHANNELS.FREE_PREVIEW, FreeCommandPreviewPayloadSchema);
  add(IPC_REQUEST_CHANNELS.FREE_RUN, FreeCommandRunPayloadSchema);
  add(IPC_REQUEST_CHANNELS.COMMAND_CANCEL, CommandCancelPayloadSchema);
  add(IPC_REQUEST_CHANNELS.PARSER_PARSE, ParsePayloadSchema);
  add(IPC_REQUEST_CHANNELS.HISTORY_LIST, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.HISTORY_SAVE, HistorySavePayloadSchema);
  add(IPC_REQUEST_CHANNELS.HISTORY_DELETE, HistoryIdPayloadSchema);
  add(IPC_REQUEST_CHANNELS.HISTORY_CLEAR_LOCAL, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.HISTORY_TOUCH, HistoryIdPayloadSchema);
  add(IPC_REQUEST_CHANNELS.HISTORY_GET_RAW, HistoryIdPayloadSchema);
  add(IPC_REQUEST_CHANNELS.HISTORY_EXPORT_DOCUMENT, emptyPayloadSchema);
  add(IPC_REQUEST_CHANNELS.HISTORY_IMPORT_DOCUMENT, HistoryImportPayloadSchema);
  add(IPC_REQUEST_CHANNELS.EXPORT_SAVE, ExportPayloadSchema);
  return routes;
}
