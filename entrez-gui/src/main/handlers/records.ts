/** Record handlers: summary, fetch, links and epost. */
import type { RouteTable } from '../ipc';
import { IPC_EVENT_CHANNELS, IPC_REQUEST_CHANNELS } from '../../shared/ipc';
import { LIMITS } from '../../shared/limits';
import { buildEpostPlan, buildFetchPlan, buildLinksPlan, buildSummaryPlan } from '../../core/commands/builders';
import { parseEntrezText, parseXmlSafe } from '../../core/parser/xml';
import { NO_RECORDS_WARNING, isRecordlessFetchOutput, missingIdsWarning, missingRequestedIds } from '../../core/parser/fetchOutput';
import type { ParserOutput } from '../../shared/parser';
import type { EpostPayload, EpostResult, FetchPayload, FetchResult, LinksPayload, LinksResult, SummaryPayload, SummaryResult } from '../../shared/domain';
import type { HistoryChangedEvent, NcbiHistoryEntry } from '../../shared/history';
import { emitEvent, nowIso, setHandler, type HandlerContext } from './context';
import { clampWarnings, failOnUpstreamError, limitsFor, makeExecution, runChecked } from './execution';

export function registerRecords(routes: RouteTable, ctx: HandlerContext): void {
  const { deps, getWin, emitProgress, ensureHistoryLoaded, cacheResult } = ctx;

  // --- summary ---
  setHandler(routes, IPC_REQUEST_CHANNELS.SUMMARY_RUN, async (payload, request) => {
    const p = payload as SummaryPayload;
    const settings = deps.getSettings();
    const plan = buildSummaryPlan(p);
    const started = Date.now();
    emitProgress(request.requestId, 'validating', 'Validating request');
    const { run, preview, raw: redactedRaw } = await runChecked(ctx, request.requestId, plan, limitsFor(p, settings));
    emitProgress(request.requestId, 'parsing', 'Parsing output');
    failOnUpstreamError(ctx, request.requestId, run, redactedRaw);
    const parser = parseEntrezText(redactedRaw.stdout, 'esummary', settings.maxRows);
    const rows = parser.view.kind === 'table' ? parser.view.table.rows : [];
    const result: SummaryResult = {
      requestId: request.requestId,
      warnings: parser.warnings,
      execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
      raw: redactedRaw,
      preview,
      db: p.db,
      rows: rows.map((r) => {
        const rec = r as Record<string, unknown>;
        const uid = String(rec.uid ?? rec.Id ?? rec.UID ?? '');
        return { uid, fields: rec as unknown as Record<string, import('../../shared/errors').SafeValue> };
      }),
      totalRows: rows.length,
    };
    cacheResult(request.requestId, redactedRaw, result, 'xml');
    emitProgress(request.requestId, 'done', 'Done');
    return result;
  });

  // --- fetch ---
  setHandler(routes, IPC_REQUEST_CHANNELS.FETCH_RUN, async (payload, request) => {
    const p = payload as FetchPayload;
    const settings = deps.getSettings();
    const plan = buildFetchPlan(p);
    const started = Date.now();
    emitProgress(request.requestId, 'validating', 'Validating request');
    const { run, preview, raw: redactedRaw } = await runChecked(ctx, request.requestId, plan, limitsFor(p, settings));
    emitProgress(request.requestId, 'parsing', 'Parsing output');
    failOnUpstreamError(ctx, request.requestId, run, redactedRaw);
    if (isRecordlessFetchOutput(redactedRaw.stdout)) {
      // A successful run that holds no record (unknown ID, empty set): a normal result with a warning.
      const emptyParser: ParserOutput = { schema: 'text', view: { kind: 'raw', format: 'text', preview: redactedRaw.stdout.slice(0, LIMITS.MAX_PREVIEW_TEXT_CHARS) }, recordCount: 0, warnings: [] };
      const emptyResult: FetchResult = {
        requestId: request.requestId,
        warnings: [NO_RECORDS_WARNING],
        execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
        raw: redactedRaw,
        preview,
        db: p.db,
        format: p.format,
        parser: emptyParser,
        records: [],
        totalRecords: 0,
      };
      cacheResult(request.requestId, redactedRaw, emptyResult, p.format);
      emitProgress(request.requestId, 'done', 'Done');
      return emptyResult;
    }
    const parser = parseEntrezText(redactedRaw.stdout, undefined, settings.maxRows);
    const fetchWarnings = [...parser.warnings];
    if (p.format === 'xml' && p.db.trim().toLowerCase() === 'pubmed' && p.ids && p.ids.length > 0 && parser.schema === 'efetch-pubmed' && parser.view.kind === 'table' && !parser.view.table.truncated && !redactedRaw.stdoutTruncated) {
      const pmids = parser.view.table.rows.map((r) => (typeof r.pmid === 'string' ? r.pmid.trim() : ''));
      if (pmids.length > 0 && pmids.every((id) => id !== '')) {
        const window = p.ids.slice(Math.max(0, p.retstart ?? 0), Math.max(0, p.retstart ?? 0) + Math.max(1, p.retmax ?? 20));
        const missing = missingRequestedIds(window, new Set(pmids), redactedRaw.stdout);
        if (missing.length > 0) fetchWarnings.push(missingIdsWarning(missing));
      }
    }
    const records: Array<Record<string, unknown>> = parser.view.kind === 'table'
      ? (parser.view.table.rows as Array<Record<string, unknown>>)
      : parser.view.kind === 'raw'
        ? [{ raw: parser.view.preview }]
        : [{ root: (parser.view.kind === 'tree' ? parser.view.root.name : 'xml') }];
    const result: FetchResult = {
      requestId: request.requestId,
      warnings: clampWarnings(fetchWarnings),
      execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
      raw: redactedRaw,
      preview,
      db: p.db,
      format: p.format,
      parser,
      records: records as unknown as FetchResult['records'],
      totalRecords: parser.recordCount,
    };
    cacheResult(request.requestId, redactedRaw, result, p.format);
    emitProgress(request.requestId, 'done', 'Done');
    return result;
  });

  // --- links ---
  setHandler(routes, IPC_REQUEST_CHANNELS.LINKS_RUN, async (payload, request) => {
    const p = payload as LinksPayload;
    const settings = deps.getSettings();
    const plan = buildLinksPlan(p);
    const started = Date.now();
    emitProgress(request.requestId, 'validating', 'Validating request');
    const { run, preview, raw: redactedRaw } = await runChecked(ctx, request.requestId, plan, limitsFor(p, settings));
    emitProgress(request.requestId, 'parsing', 'Parsing output');
    failOnUpstreamError(ctx, request.requestId, run, redactedRaw);
    const parser = parseEntrezText(redactedRaw.stdout, p.mode === 'available' ? 'einfo' : 'elink', settings.maxRows);
    const groups: Array<{ sourceDb: string; targetDb: string; links: Array<{ sourceUid: string; targetUids: string[] }>; truncated: boolean }> = [];
    const availableTargets: string[] = [];
    try {
      const { root } = parseXmlSafe(redactedRaw.stdout);
      if (p.mode === 'available' && root.name === 'eInfoResult') {
        // Current EDirect einfo: DbInfo > LinkList > Link > DbTo.
        const dbInfo = root.children.find((c) => c.name === 'DbInfo');
        const linkList = (dbInfo ? dbInfo.children.find((c) => c.name === 'LinkList') : root.children.find((c) => c.name === 'LinkList'));
        if (linkList) {
          for (const link of linkList.children.filter((c) => c.name === 'Link')) {
            const dbTo = link.children.find((c) => c.name === 'DbTo')?.text;
            if (dbTo) availableTargets.push(dbTo);
          }
        }
      }
      if (p.mode !== 'available' && root.name === 'ENTREZ_DIRECT') {
        // EDirect elink prints the target database and a flattened list of
        // linked UIDs as an ENTREZ_DIRECT message.
        const targetDb = root.children.find((c) => c.name === 'Db')?.text ?? p.targetDb ?? p.db;
        const targetUids = root.children.filter((c) => c.name === 'Id').map((c) => c.text).filter(Boolean);
        const sourceIds = p.ids ?? [];
        const sourceUid = sourceIds.length === 1 ? sourceIds[0] : sourceIds.join(',');
        if (targetUids.length > 0) {
          groups.push({ sourceDb: p.db, targetDb, links: [{ sourceUid, targetUids }], truncated: false });
        }
      }
      const linkSets = root.children.filter((c) => c.name === 'LinkSet');
      for (const ls of linkSets) {
        const dbFrom = ls.children.find((c) => c.name === 'DbFrom')?.text ?? p.db;
        if (p.mode === 'available') {
          // Legacy LinkInfo output (kept for compatibility).
          for (const info of ls.children.filter((c) => c.name === 'LinkInfo')) {
            const dbTo = info.children.find((c) => c.name === 'DbTo')?.text;
            if (dbTo) availableTargets.push(dbTo);
          }
          if (ls.children.some((c) => c.name === 'DbTo') && !ls.children.some((c) => c.name === 'LinkInfo')) {
            for (const n of ls.children.filter((c) => c.name === 'DbTo')) { if (n.text) availableTargets.push(n.text); }
          }
        } else {
          // elink modes: populate groups only; availableTargets remain empty.
          const idList = ls.children.find((c) => c.name === 'IdList');
          const sourceIds = idList ? idList.children.filter((c) => c.name === 'Id').map((c) => c.text).filter(Boolean) : (p.ids ?? []);
          for (const ldb of ls.children.filter((c) => c.name === 'LinkSetDb')) {
            const dbTo = ldb.children.find((c) => c.name === 'DbTo')?.text ?? (p.targetDb ?? '');
            const targetUids = ldb.children.filter((c) => c.name === 'Link').map((l) => l.children.find((c) => c.name === 'Id')?.text ?? l.text).filter(Boolean);
            const links = sourceIds.length > 0
              ? [{ sourceUid: sourceIds[0] ?? '', targetUids }, ...sourceIds.slice(1).map((sid) => ({ sourceUid: sid, targetUids: [] as string[] }))]
              : [{ sourceUid: '', targetUids }];
            groups.push({ sourceDb: dbFrom, targetDb: dbTo, links, truncated: false });
          }
        }
      }
    } catch { /* leave groups/availableTargets empty */ }
    const result: LinksResult = {
      requestId: request.requestId,
      warnings: parser.warnings,
      execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length),
      raw: redactedRaw,
      preview,
      mode: p.mode,
      groups,
      availableTargets: p.mode === 'available' ? Array.from(new Set(availableTargets)) : [],
    };
    cacheResult(request.requestId, redactedRaw, result, 'xml');
    emitProgress(request.requestId, 'done', 'Done');
    return result;
  });

  // --- epost ---
  setHandler(routes, IPC_REQUEST_CHANNELS.EPOST_RUN, async (payload, request) => {
    const p = payload as EpostPayload;
    const settings = deps.getSettings();
    const plan = buildEpostPlan(p);
    const started = Date.now();
    emitProgress(request.requestId, 'validating', 'Validating request');
    const { run, preview, raw: redactedRaw } = await runChecked(ctx, request.requestId, plan, limitsFor(p, settings));
    emitProgress(request.requestId, 'parsing', 'Parsing output');
    failOnUpstreamError(ctx, request.requestId, run, redactedRaw);
    const { root } = parseXmlSafe(redactedRaw.stdout);
    const webEnv = root.children.find((c) => c.name === 'WebEnv')?.text ?? '';
    const qk = root.children.find((c) => c.name === 'QueryKey')?.text ?? '0';
    const queryKey = Number(qk);
    const countNode = root.children.find((c) => c.name === 'Count')?.text;
    const count = countNode ? Number(countNode) : p.ids.length;
    const historyEntryId = request.requestId;
    await ensureHistoryLoaded();
    const entry: NcbiHistoryEntry = { id: historyEntryId, label: p.label ?? `epost ${p.db}`, db: p.db, createdAt: nowIso(), lastUsedAt: nowIso(), kind: 'ncbi', webEnv, queryKey, count: Number.isFinite(count) ? count : p.ids.length };
    await deps.historyStore.saveNcbi(entry);
    emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'saved', historyId: historyEntryId } satisfies HistoryChangedEvent);
    const result: EpostResult = {
      requestId: request.requestId, warnings: [], execution: makeExecution(started, run, redactedRaw.stdout.length, redactedRaw.stderr.length), raw: redactedRaw, preview,
      db: p.db, webEnv, queryKey, count: Number.isFinite(count) ? count : p.ids.length, historyEntryId,
    };
    cacheResult(request.requestId, redactedRaw, result, 'xml');
    emitProgress(request.requestId, 'done', 'Done');
    return result;
  });
}
