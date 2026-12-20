/** Search handler: nquire ESearch, esummary for the page, optional NCBI history session. */
import type { RouteTable } from '../ipc';
import { IPC_EVENT_CHANNELS, IPC_REQUEST_CHANNELS } from '../../shared/ipc';
import { LIMITS } from '../../shared/limits';
import type { NormalizedError, RawOutput } from '../../shared/errors';
import type { CommandPreview } from '../../shared/app';
import { PUBMED_MAX_RECORDS, SEARCH_SUMMARY_MAX_IDS, SearchTermError, buildSearchHistoryPlan, buildSearchNquirePlan, buildSearchSummaryPlan, prepareNquireTerm } from '../../core/commands/builders';
import { extractSearchRecords, parseESearchResult } from '../../core/parser/searchResults';
import { detectUpstreamError, parseXmlSafe } from '../../core/parser/xml';
import type { ProcessRunResult } from '../../core/runner/types';
import type { SearchPayload, SearchRecord, SearchResult } from '../../shared/domain';
import type { HistoryChangedEvent, NcbiHistoryEntry } from '../../shared/history';
import { emitEvent, nowIso, type HandlerContext } from './context';
import { clampWarnings, failFromRun, makeExecution, mapRunFailure, rawFromRun, runPlan, stageOutcomesToSafe, successRun, type SearchSession } from './execution';

export function registerSearch(routes: RouteTable, ctx: HandlerContext): void {
  const { deps, inFlight, getWin, emitProgress, ensureHistoryLoaded, redactText, redactDeep, cacheResult } = ctx;

  // --- search ---
  // One direct ESearch request (nquire), one esummary for the page, and, when a
  // NCBI session cannot come from the request, an esearch | efetch | epost
  // pipeline. One AbortController and one deadline cover every step (ADR-008).
  routes.set(IPC_REQUEST_CHANNELS.SEARCH_RUN, {
    channel: IPC_REQUEST_CHANNELS.SEARCH_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.schema,
    handler: async (payload, request) => {
      const p = payload as SearchPayload;
      const settings = deps.getSettings();
      const started = Date.now();
      emitProgress(request.requestId, 'validating', 'Validating request');
      const timeoutMs = p.timeoutMs ?? settings.timeoutMs;
      const stdoutLimit = p.stdoutLimitBytes ?? settings.stdoutLimitBytes;
      const stderrLimit = p.stderrLimitBytes ?? settings.stderrLimitBytes;
      const db = p.db.trim().toLowerCase();

      let nquirePlan: ReturnType<typeof buildSearchNquirePlan>;
      try {
        prepareNquireTerm(p.term);
        nquirePlan = buildSearchNquirePlan(p, { useHistory: p.useHistory === true });
      } catch (e) {
        if (!(e instanceof SearchTermError)) throw e;
        emitProgress(request.requestId, 'error', 'Validation failed');
        throw Object.assign(new Error(e.message), {
          normalized: { code: 'VALIDATION_ERROR', message: e.message, stage: 'validation', retryable: false, correlationId: request.requestId } satisfies NormalizedError,
        });
      }

      const session: SearchSession = { ac: new AbortController(), deadlineAt: started + timeoutMs };
      inFlight.set(request.requestId, session.ac);
      try {
        const runs: ProcessRunResult[] = [];
        const previews: CommandPreview[] = [];

        const throwUpstream = (upstream: NonNullable<ReturnType<typeof detectUpstreamError>>, run: ProcessRunResult, redacted: RawOutput): never => {
          const err: NormalizedError = {
            code: upstream.code,
            message: upstream.message,
            stage: 'parse',
            retryable: upstream.code === 'NETWORK_ERROR',
            correlationId: request.requestId,
            details: { stageOutcomes: stageOutcomesToSafe(run), stdoutTruncated: redacted.stdoutTruncated, stderrTruncated: redacted.stderrTruncated, partialStdout: redacted.stdout.slice(0, 8192) },
          };
          emitProgress(request.requestId, 'error', 'Upstream error');
          throw Object.assign(new Error(err.message), { normalized: err });
        };

        // A step that must succeed: any failure ends the search.
        const mustRun = async (plan: ReturnType<typeof buildSearchNquirePlan>): Promise<{ run: ProcessRunResult; raw: RawOutput }> => {
          const out = await runPlan(ctx, request.requestId, plan, timeoutMs, stdoutLimit, stderrLimit, session);
          if ('error' in out) {
            emitProgress(request.requestId, 'error', 'Command failed');
            throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) });
          }
          runs.push(out.run);
          previews.push(out.preview);
          const raw = rawFromRun(out.run, stdoutLimit, stderrLimit);
          const redacted: RawOutput = { ...raw, stdout: await redactText(raw.stdout), stderr: await redactText(raw.stderr) };
          if (!successRun(out.run)) await failFromRun(ctx, request.requestId, out.run, stdoutLimit, stderrLimit);
          return { run: out.run, raw: redacted };
        };

        // 1) ESearch through nquire: count, ordered IDs, translation, warnings, session.
        const first = await mustRun(nquirePlan);
        emitProgress(request.requestId, 'parsing', 'Parsing output');
        let parsed: ReturnType<typeof parseESearchResult>;
        try {
          parsed = parseESearchResult(first.raw.stdout);
        } catch (e) {
          const upstream = detectUpstreamError(first.raw.stdout);
          if (upstream) throwUpstream(upstream, first.run, first.raw);
          const err: NormalizedError = {
            code: 'INVALID_XML',
            message: `ESearch output is not valid eSearchResult XML: ${e instanceof Error ? e.message : 'parse error'}`.slice(0, 512),
            stage: 'parse',
            retryable: false,
            correlationId: request.requestId,
            details: { stageOutcomes: stageOutcomesToSafe(first.run), partialStdout: first.raw.stdout.slice(0, 8192) },
          };
          emitProgress(request.requestId, 'error', 'Parse failed');
          throw Object.assign(new Error(err.message), { normalized: err });
        }
        if (parsed.upstreamError) {
          const code = /rate limit/i.test(parsed.upstreamError) ? 'RATE_LIMITED' : 'UPSTREAM_ERROR';
          throwUpstream({ code, message: parsed.upstreamError.slice(0, 256) }, first.run, first.raw);
        }

        const count = parsed.count;
        const ids = parsed.ids;
        const retstart = parsed.retstart ?? p.retstart ?? 0;
        const retmax = parsed.retmax !== undefined && parsed.retmax > 0 ? parsed.retmax : (p.retmax ?? 20);
        let webEnv = parsed.webEnv;
        let queryKey = parsed.queryKey;
        const warnings: string[] = [...parsed.warnings];
        // The NCBI session of a PubMed search stops at 9,999 records: for larger
        // results it is replaced by a session that holds every record.
        if (p.useHistory && db === 'pubmed' && count > PUBMED_MAX_RECORDS) {
          webEnv = undefined;
          queryKey = undefined;
        }

        // 2) Summaries for the page. A failure here keeps the IDs; cancellation
        // and the overall timeout still end the search.
        let records: SearchRecord[] | undefined;
        if (ids.length > SEARCH_SUMMARY_MAX_IDS) {
          warnings.push(`Titles, authors, and years are not loaded for more than ${SEARCH_SUMMARY_MAX_IDS} results per page; only IDs are shown.`);
        } else if (ids.length > 0) {
          const summaryWarning = (reason: string): void => { warnings.push(`Titles, authors, and years are unavailable: ${reason}`); };
          const out = await runPlan(ctx, request.requestId, buildSearchSummaryPlan(db, ids), timeoutMs, stdoutLimit, stderrLimit, session);
          if ('error' in out) {
            if (out.error.code === 'CANCELLED' || out.error.code === 'TIMEOUT') {
              emitProgress(request.requestId, 'error', 'Command failed');
              throw Object.assign(new Error(out.error.message), { normalized: await redactDeep(out.error) });
            }
            summaryWarning(`esummary could not start (${out.error.message}).`);
          } else {
            runs.push(out.run);
            previews.push(out.preview);
            if (out.run.cancelled || out.run.timedOut) await failFromRun(ctx, request.requestId, out.run, stdoutLimit, stderrLimit);
            const raw = rawFromRun(out.run, stdoutLimit, stderrLimit);
            const stdout = await redactText(raw.stdout);
            if (!successRun(out.run)) {
              summaryWarning(`esummary failed (${mapRunFailure(out.run, request.requestId).message}).`);
            } else if (raw.stdoutTruncated) {
              summaryWarning('esummary output exceeded the output limit.');
            } else {
              const upstream = detectUpstreamError(stdout);
              if (upstream) {
                summaryWarning(`esummary reported an error (${upstream.message}).`);
              } else {
                const outcome = extractSearchRecords(stdout, ids);
                if (outcome.ok) records = outcome.records;
                else summaryWarning(`${outcome.reason}.`);
              }
            }
          }
        }

        // 3) NCBI history session when the request did not return a usable one.
        if (p.useHistory && count > 0 && !(webEnv && queryKey !== undefined)) {
          const hist = await mustRun(buildSearchHistoryPlan(p));
          try {
            const { root } = parseXmlSafe(hist.raw.stdout);
            const w = root.children.find((c) => c.name === 'WebEnv')?.text;
            const qk = root.children.find((c) => c.name === 'QueryKey')?.text;
            if (w) webEnv = w;
            if (qk && Number.isFinite(Number(qk))) queryKey = Number(qk);
          } catch { /* history remains unavailable */ }
          if (!(webEnv && queryKey !== undefined)) warnings.push('The NCBI history session could not be created.');
        }

        const preview: CommandPreview = {
          display: previews.map((pv) => pv.display).join('\n'),
          stages: previews.flatMap((pv) => pv.stages),
          warnings: [],
        };
        let outcomeIndex = 0;
        const combined = { stageOutcomes: runs.flatMap((r) => r.stageOutcomes).map((o) => ({ ...o, index: outcomeIndex++ })) };
        const stderrBytes = runs.reduce((n, r) => n + r.stderr.length, 0);
        const result: SearchResult = {
          requestId: request.requestId,
          warnings: clampWarnings(warnings),
          execution: makeExecution(started, combined, first.raw.stdout.length, stderrBytes),
          raw: first.raw,
          preview,
          db: p.db,
          count,
          retstart,
          retmax,
          ids,
          ...(records ? { records } : {}),
          ...(parsed.queryTranslation ? { queryTranslation: parsed.queryTranslation } : {}),
          ...(webEnv ? { webEnv } : {}),
          ...(queryKey !== undefined && !Number.isNaN(queryKey) ? { queryKey } : {}),
        };
        cacheResult(request.requestId, first.raw, result, 'xml');

        if (p.useHistory && webEnv && queryKey !== undefined && !Number.isNaN(queryKey)) {
          await ensureHistoryLoaded();
          const entry: NcbiHistoryEntry = { id: request.requestId, label: p.term.slice(0, 120) || 'Search history', db: p.db, createdAt: nowIso(), lastUsedAt: nowIso(), kind: 'ncbi', webEnv, queryKey, count, query: p.term.slice(0, LIMITS.MAX_TERM_CHARS) };
          await deps.historyStore.saveNcbi(entry);
          emitEvent(getWin(), IPC_EVENT_CHANNELS.HISTORY_CHANGED, { reason: 'saved', historyId: entry.id } satisfies HistoryChangedEvent);
        }

        emitProgress(request.requestId, 'done', 'Done');
        return result;
      } finally {
        inFlight.delete(request.requestId);
      }
    },
  });
}
