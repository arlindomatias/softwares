/** History handlers: list, save, delete, clear, touch, raw, export and import. */
import type { RouteTable } from '../ipc';
import { IPC_EVENT_CHANNELS, IPC_REQUEST_CHANNELS } from '../../shared/ipc';
import type { NormalizedError } from '../../shared/errors';
import type { HistoryChangedEvent, HistoryDeletePayload, HistoryGetRawPayload, HistoryListResult, HistoryMutationResult, HistorySavePayload, HistoryTouchPayload, LocalHistoryEntry } from '../../shared/history';
import type { HistoryExportDocumentV1, HistoryImportPayload } from '../../shared/export';
import { emitEvent, nowIso, setHandler, type HandlerContext } from './context';

export function registerHistory(routes: RouteTable, ctx: HandlerContext): void {
  const { deps, getWin, ensureHistoryLoaded } = ctx;

  // --- history ---
  setHandler(routes, IPC_REQUEST_CHANNELS.HISTORY_LIST, async (_payload, request) => {
    await ensureHistoryLoaded();
    const entries = await deps.historyStore.list();
    return { requestId: request.requestId, warnings: [], entries } satisfies HistoryListResult;
  });

  setHandler(routes, IPC_REQUEST_CHANNELS.HISTORY_SAVE, async (payload, request) => {
    await ensureHistoryLoaded();
    const p = payload as HistorySavePayload;
    const saved = await deps.historyStore.save(p.entry);
    emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'saved', historyId: saved.id } satisfies HistoryChangedEvent);
    return { requestId: request.requestId, warnings: [], historyId: saved.id, removed: false } satisfies HistoryMutationResult;
  });

  setHandler(routes, IPC_REQUEST_CHANNELS.HISTORY_DELETE, async (payload, request) => {
    await ensureHistoryLoaded();
    const p = payload as HistoryDeletePayload;
    const removed = await deps.historyStore.delete(p.historyId);
    emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'deleted', historyId: p.historyId } satisfies HistoryChangedEvent);
    return { requestId: request.requestId, warnings: [], historyId: p.historyId, removed } satisfies HistoryMutationResult;
  });

  setHandler(routes, IPC_REQUEST_CHANNELS.HISTORY_CLEAR_LOCAL, async (_payload, request) => {
    await ensureHistoryLoaded();
    const removed = await deps.historyStore.clearLocal();
    emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'cleared' } satisfies HistoryChangedEvent);
    return { requestId: request.requestId, warnings: [], removed };
  });

  setHandler(routes, IPC_REQUEST_CHANNELS.HISTORY_TOUCH, async (payload, request) => {
    await ensureHistoryLoaded();
    const p = payload as HistoryTouchPayload;
    await deps.historyStore.touch(p.historyId);
    emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'touched', historyId: p.historyId } satisfies HistoryChangedEvent);
    return { requestId: request.requestId, warnings: [], historyId: p.historyId, removed: false } satisfies HistoryMutationResult;
  });

  setHandler(routes, IPC_REQUEST_CHANNELS.HISTORY_GET_RAW, async (payload, request) => {
    await ensureHistoryLoaded();
    const p = payload as HistoryGetRawPayload;
    const raw = await deps.historyStore.getRaw(p.historyId);
    if (!raw) throw Object.assign(new Error('History raw not found'), { normalized: { code: 'NOT_FOUND', message: 'History raw snapshot not found', stage: 'storage', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
    return raw;
  });

  setHandler(routes, IPC_REQUEST_CHANNELS.HISTORY_EXPORT_DOCUMENT, async () => {
    await ensureHistoryLoaded();
    const entries = (await deps.historyStore.list()).filter((e): e is LocalHistoryEntry => e.kind === 'local');
    const doc: HistoryExportDocumentV1 = { kind: 'entrez-gui-history', schemaVersion: 1, exportedAt: nowIso(), entries };
    return doc;
  });

  setHandler(routes, IPC_REQUEST_CHANNELS.HISTORY_IMPORT_DOCUMENT, async (payload, request) => {
    await ensureHistoryLoaded();
    const p = payload as HistoryImportPayload;
    if (p.mode === 'replace') {
      await deps.historyStore.clearLocal();
    }
    for (const entry of p.document.entries) {
      await deps.historyStore.save({
        kind: 'local',
        operation: entry.operation,
        label: entry.label,
        db: entry.db,
        request: entry.request,
        summary: entry.summary,
      });
    }
    emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'imported' } satisfies HistoryChangedEvent);
    const entries = await deps.historyStore.list();
    return { requestId: request.requestId, warnings: [], entries } satisfies HistoryListResult;
  });
}
