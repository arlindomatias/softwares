import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { registerHandlers } from '../../src/main/handlers';
import { createRouteTable } from '../../src/main/routes';
import { IPC_REQUEST_CHANNELS, IPC_EVENT_CHANNELS } from '../../src/shared/ipc';
import type { ProcessRunner, ProcessRunOptions } from '../../src/core/runner/types';
import type { SearchResult, SummaryResult, FetchResult, LinksResult, EpostResult } from '../../src/shared/domain';
import type { FreeCommandRunResult } from '../../src/shared/free-command';
import type { HistoryListResult, HistoryEntry } from '../../src/shared/history';
import type { CommandProgress, DiagnosticsReport } from '../../src/shared/app';
import type { NormalizedError } from '../../src/shared/errors';
import { loadCoreFixture, cleanupTmpDirs, makeContext, makeRun, makeSecrets, makeStaticRunner, makeTmpDir, req } from './helpers';

vi.mock('electron', () => ({
  dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) },
}));

type NormalizedThrown = Error & { normalized: NormalizedError & { details?: Record<string, unknown> } };

function phases(ctx: { sentMessages: Array<{ channel: string; payload: unknown }> }): string[] {
  return ctx.sentMessages
    .filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS)
    .map((m) => (m.payload as CommandProgress).phase);
}

describe('handler integration', () => {
  beforeEach(() => {
    /* each test builds its own temp context */
  });
  afterEach(() => {
    cleanupTmpDirs();
  });

  it('SEARCH: returns esearch fixture fields and saves one NCBI history entry when useHistory is true', async () => {
    const ctx = makeContext(makeStaticRunner(loadCoreFixture('esearch.history.xml')));
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const handler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
    const payload = { db: 'pubmed', term: 'cancer', useHistory: true };
    const res = (await handler(payload, req('req_search001', payload))) as SearchResult;
    expect(res.count).toBe(2);
    expect(res.retstart).toBe(0);
    expect(res.retmax).toBe(2);
    expect(res.ids).toEqual(['12345', '67890']);
    expect(res.queryTranslation).toBe('cancer[All Fields]');
    expect(res.webEnv).toBe('MCID_abc123');
    expect(res.queryKey).toBe(1);

    const historyEvents = ctx.sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.HISTORY_CHANGED);
    expect(historyEvents).toHaveLength(1);

    const listHandler = routes.get(IPC_REQUEST_CHANNELS.HISTORY_LIST)!.handler!;
    const list = (await listHandler({}, req('req_search_list', {}))) as HistoryListResult;
    const ncbi = list.entries.filter((e: HistoryEntry) => e.kind === 'ncbi');
    expect(ncbi).toHaveLength(1);
    const entry = ncbi[0];
    expect(entry?.kind).toBe('ncbi');
    if (entry?.kind === 'ncbi') {
      expect(entry.webEnv).toBe('MCID_abc123');
      expect(entry.queryKey).toBe(1);
      expect(entry.count).toBe(2);
    }
  });

  it('SEARCH: upstream error document at exit 0 yields UPSTREAM_ERROR', async () => {
    const ctx = makeContext(makeStaticRunner(loadCoreFixture('esearch.upstream-error.txt')));
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const handler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
    const payload = { db: 'pubmed', term: 'bad[' };
    const err = (await handler(payload, req('req_search_err', payload)).catch((e: unknown) => e)) as NormalizedThrown;
    expect(['UPSTREAM_ERROR', 'RATE_LIMITED']).toContain(err.normalized.code);
    expect(phases(ctx)).toContain('error');
  });

  it('PLAT-07: rate limit response maps to RATE_LIMITED, non-retryable, with progress error and no done', async () => {
    const ctx = makeContext(makeStaticRunner('API rate limit exceeded'));
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const handler = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
    const payload = { db: 'pubmed', term: 'cancer' };
    const err = (await handler(payload, req('req_rate_limit', payload)).catch((e: unknown) => e)) as NormalizedThrown;
    expect(err.normalized.code).toBe('RATE_LIMITED');
    expect(err.normalized.retryable).toBe(false);
    const seen = phases(ctx);
    expect(seen).toContain('error');
    expect(seen).not.toContain('done');
  });

  it('SUMMARY and FETCH: parse esummary/esearch and efetch fixtures into typed results', async () => {
    const routes = createRouteTable();
    const summaryCtx = makeContext(makeStaticRunner(loadCoreFixture('esummary.success.xml')));
    registerHandlers(routes, summaryCtx.deps);
    const summaryPayload = { db: 'pubmed', ids: ['12345'] };
    const summary = (await routes.get(IPC_REQUEST_CHANNELS.SUMMARY_RUN)!.handler!(
      summaryPayload,
      req('req_summary001', summaryPayload),
    )) as SummaryResult;
    expect(summary.db).toBe('pubmed');
    expect(summary.rows).toHaveLength(1);

    const fetchRoutes = createRouteTable();
    const fetchCtx = makeContext(makeStaticRunner(loadCoreFixture('efetch.pubmed.xml')));
    registerHandlers(fetchRoutes, fetchCtx.deps);
    const fetchPayload = { db: 'pubmed', ids: ['12345'], format: 'xml' };
    const fetched = (await fetchRoutes.get(IPC_REQUEST_CHANNELS.FETCH_RUN)!.handler!(
      fetchPayload,
      req('req_fetch0001', fetchPayload),
    )) as FetchResult;
    expect(fetched.raw.stdout).toContain('<PubmedArticleSet>');
    expect(fetched.records[0]).toMatchObject({ pmid: '12345' });
  });

  it('EPOST: sends IDs on stdin and creates one NCBI history entry', async () => {
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return makeRun(options, { stdout: Buffer.from(loadCoreFixture('epost.success.xml')) });
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const payload = { db: 'pubmed', ids: ['12345', '67890'] };
    const res = (await routes.get(IPC_REQUEST_CHANNELS.EPOST_RUN)!.handler!(
      payload,
      req('req_epost0001', payload),
    )) as EpostResult;
    expect(captured?.input).toBe('12345\n67890\n');
    expect((captured?.stages[0].command.argv as string[]).join(' ')).toContain('-db');
    expect(res.webEnv).toBe('MCID_epost_123');
    expect(res.queryKey).toBe(1);
    expect(res.count).toBe(2);

    const list = (await routes.get(IPC_REQUEST_CHANNELS.HISTORY_LIST)!.handler!({}, req('req_epost_list', {}))) as HistoryListResult;
    expect(list.entries.filter((e) => e.kind === 'ncbi')).toHaveLength(1);
  });

  it('LINKS-02: mode available uses einfo argv and fills availableTargets only', async () => {
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return makeRun(options, { stdout: Buffer.from(loadCoreFixture('einfo.success.xml')) });
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const payload = { db: 'pubmed', mode: 'available' as const };
    const route = routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!;
    expect(route.schema.safeParse(payload).success).toBe(true);
    const res = (await route.handler!(payload, req('req_links_avail', payload))) as LinksResult;
    expect(path.basename(String(captured?.stages[0].command.argv[0]))).toBe('einfo');
    expect(captured?.stages[0].command.argv).toEqual([captured?.stages[0].command.argv[0], '-db', 'pubmed']);
    expect(res.mode).toBe('available');
    expect(res.availableTargets).toEqual(['pmc', 'protein']);
    expect(res.groups).toEqual([]);
  });

  it('LINKS-02: elink target/neighbors modes populate groups and keep availableTargets empty', async () => {
    const ctx = makeContext(makeStaticRunner(loadCoreFixture('elink.success.xml')));
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const links = routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!.handler!;
    const targetPayload = { db: 'pubmed', ids: ['12345'], mode: 'target' as const, targetDb: 'pmc' };
    const targetRes = (await links(targetPayload, req('req_links_target', targetPayload))) as LinksResult;
    expect(targetRes.groups).toHaveLength(2);
    expect(targetRes.groups[0]).toMatchObject({ sourceDb: 'pubmed', targetDb: 'pubmed' });
    expect(targetRes.groups[0].links[0].targetUids).toEqual(['99999', '88888']);
    expect(targetRes.availableTargets).toEqual([]);

    const neighborsPayload = { db: 'pubmed', ids: ['12345'], mode: 'neighbors' as const };
    const neighborRes = (await links(neighborsPayload, req('req_links_neigh', neighborsPayload))) as LinksResult;
    expect(neighborRes.groups.length).toBeGreaterThan(0);
    expect(neighborRes.availableTargets).toEqual([]);
  });

  it('HISTORY-02: search WebEnv/queryKey round-trips through summary, fetch, and links without IDs', async () => {
    const fixtures: Record<string, string> = {
      nquire: loadCoreFixture('esearch.nquire.xml'),
      esummary: loadCoreFixture('esummary.pubmed.xml'),
      efetch: loadCoreFixture('efetch.pubmed.xml'),
      elink: loadCoreFixture('elink.success.xml'),
    };
    const calls: ProcessRunOptions[] = [];
    const runner: ProcessRunner = {
      async run(options) {
        calls.push(options);
        // The final stage determines what the pipeline prints.
        const argv = options.stages[options.stages.length - 1].command.argv.map(String);
        const tool = path.basename(argv[0]);
        const stdout = tool === 'efetch' && argv.includes('uid') ? '12345\n67890\n' : fixtures[tool];
        if (!stdout) throw new Error(`unexpected tool: ${tool}`);
        return makeRun(options, { stdout: Buffer.from(stdout) });
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);

    const searchPayload = { db: 'pubmed', term: 'cancer', useHistory: true };
    const searchRes = (await routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!(
      searchPayload,
      req('req_h2_search', searchPayload),
    )) as SearchResult;
    expect(searchRes.webEnv).toBe('MCID_abc123');
    expect(searchRes.queryKey).toBe(1);
    const webEnv = searchRes.webEnv as string;
    const queryKey = searchRes.queryKey as number;

    const summaryPayload = { db: 'pubmed', webEnv, queryKey };
    await routes.get(IPC_REQUEST_CHANNELS.SUMMARY_RUN)!.handler!(summaryPayload, req('req_h2_summary', summaryPayload));
    const fetchPayload = { db: 'pubmed', webEnv, queryKey, format: 'xml' as const };
    await routes.get(IPC_REQUEST_CHANNELS.FETCH_RUN)!.handler!(fetchPayload, req('req_h2_fetch', fetchPayload));
    const linksPayload = { db: 'pubmed', mode: 'neighbors' as const, webEnv, queryKey };
    await routes.get(IPC_REQUEST_CHANNELS.LINKS_RUN)!.handler!(linksPayload, req('req_h2_links', linksPayload));

    expect(calls.map((c) => c.stages.map((s) => path.basename(String(s.command.argv[0]))))).toEqual([
      ['nquire'], // count, ordered page, and the NCBI session in one request
      ['esummary'], // titles, authors, and years of the page
      ['efetch', 'esummary'],
      ['efetch'],
      ['elink'],
    ]);
    // History sessions travel as an ENTREZ_DIRECT message on stdin, never as argv.
    for (const call of calls.slice(2)) {
      expect(call.input).toContain(`<WebEnv>${webEnv}</WebEnv>`);
      expect(call.input).toContain(`<QueryKey>${queryKey}</QueryKey>`);
      for (const stage of call.stages) {
        for (const flag of ['-id', '-WebEnv', '-query_key']) expect(stage.command.argv).not.toContain(flag);
      }
    }
  });

  it('HISTORY-03: local history save/list/touch/raw/delete round-trip removes raw snapshot', async () => {
    const ctx = makeContext(makeStaticRunner(''));
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const saveHandler = routes.get(IPC_REQUEST_CHANNELS.HISTORY_SAVE)!.handler!;
    const saved = (await saveHandler(
      {
        entry: {
          kind: 'local',
          operation: 'search',
          label: 'Local search fixture',
          db: 'pubmed',
          request: {
            operation: 'search',
            db: 'pubmed',
            summary: 'cancer',
            params: { term: 'cancer' },
          },
          summary: { count: 2, idsPreview: ['12345', '67890'], truncated: false },
          rawSnapshot: 'RAW-SNAPSHOT-CONTENT',
        },
      },
      req('req_hsave0001', {}),
    )) as { historyId: string };

    const listHandler = routes.get(IPC_REQUEST_CHANNELS.HISTORY_LIST)!.handler!;
    const listed = (await listHandler({}, req('req_hlist0001', {}))) as HistoryListResult;
    const local = listed.entries.find((e) => e.kind === 'local');
    expect(local).toBeDefined();
    expect(local?.id).toBe(saved.historyId);
    if (local?.kind === 'local') {
      expect(local.rawRef).toBeTruthy();
      const rawPath = path.join(ctx.userDataDir, 'history', 'raw', String(local.rawRef));
      expect(fs.existsSync(rawPath)).toBe(true);
      const raw = (await routes.get(IPC_REQUEST_CHANNELS.HISTORY_GET_RAW)!.handler!(
        { historyId: saved.historyId },
        req('req_hraw00001', {}),
      )) as { raw: { stdout: string } };
      expect(raw.raw.stdout).toBe('RAW-SNAPSHOT-CONTENT');

      const touched = (await routes.get(IPC_REQUEST_CHANNELS.HISTORY_TOUCH)!.handler!(
        { historyId: saved.historyId },
        req('req_htouch001', {}),
      )) as { removed: boolean };
      expect(touched.removed).toBe(false);

      const deleted = (await routes.get(IPC_REQUEST_CHANNELS.HISTORY_DELETE)!.handler!(
        { historyId: saved.historyId },
        req('req_hdel00001', {}),
      )) as { removed: boolean };
      expect(deleted.removed).toBe(true);
      expect(fs.existsSync(rawPath)).toBe(false);
      const after = (await listHandler({}, req('req_hlist0002', {}))) as HistoryListResult;
      expect(after.entries.find((e) => e.id === saved.historyId)).toBeUndefined();
      const missingRaw = (await routes.get(IPC_REQUEST_CHANNELS.HISTORY_GET_RAW)!.handler!(
        { historyId: saved.historyId },
        req('req_hraw00002', {}),
      ).catch((e: unknown) => e)) as NormalizedThrown;
      expect(missingRaw.normalized.code).toBe('NOT_FOUND');
    }
  });

  it('EXEC-06/07: secret env appears only in child env and is redacted from outputs and events', async () => {
    const sentinelKey = 'SENTINEL_API_KEY_DO_NOT_LEAK';
    const sentinelEmail = 'SENTINEL_EMAIL_DO_NOT_LEAK@example.com';
    let captured: ProcessRunOptions | undefined;
    const runner: ProcessRunner = {
      async run(options) {
        captured = options;
        return makeRun(options, {
          stdout: Buffer.from(`ok ${sentinelKey} ${sentinelEmail}`),
          stderr: Buffer.from(`stderr ${sentinelKey}`),
        });
      },
    };
    const ctx = makeContext(runner, { secrets: makeSecrets({ apiKey: sentinelKey, email: sentinelEmail }) });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const payload = { text: 'esearch -db pubmed -query cancer', dryRun: false };
    const res = (await routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(
      payload,
      req('req_secret_env', payload),
    )) as FreeCommandRunResult;

    const env = captured?.stages[0].command.env as Record<string, string>;
    expect(env.NCBI_API_KEY).toBe(sentinelKey);
    expect(env.EMAIL).toBe(sentinelEmail);
    expect((captured?.stages[0].command.argv as string[]).join(' ')).not.toContain(sentinelKey);
    expect(JSON.stringify(res.preview)).not.toContain(sentinelKey);
    expect(JSON.stringify(res.preview)).not.toContain(sentinelEmail);
    expect(res.raw.stdout).not.toContain(sentinelKey);
    expect(res.raw.stdout).not.toContain(sentinelEmail);
    expect(res.raw.stderr).not.toContain(sentinelKey);
    for (const message of ctx.sentMessages) {
      expect(JSON.stringify(message.payload)).not.toContain(sentinelKey);
      expect(JSON.stringify(message.payload)).not.toContain(sentinelEmail);
    }
  });

  it('EXEC-12: reports the failing stage, not the upstream stage it killed with SIGPIPE', async () => {
    const ctx = makeContext({
      async run(options) {
        return makeRun(options, {
          stageOutcomes: [
            { index: 0, exitCode: null, signal: 'SIGPIPE', killedBy: 'pipeline-error' },
            { index: 1, exitCode: 2, signal: null, killedBy: 'pipeline-error' },
          ],
        });
      },
    });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const payload = { text: 'efetch -db pubmed -id 1 -format xml | xtract -pattern PubmedArticle -element PMID', dryRun: false };
    const err = (await routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(payload, req('req_sigpipe01', payload)).catch(
      (e: unknown) => e,
    )) as NormalizedThrown;
    expect(err.normalized.code).toBe('COMMAND_FAILED');
    expect(err.normalized.details?.stageIndex).toBe(1);
  });

  it('EXEC-12: exit codes and spawn errors map to the exact normalized codes', async () => {
    const cases: Array<{ code: string; expected: string; overrides: Partial<ReturnType<typeof makeRun>> }> = [
      {
        code: 'exit3',
        expected: 'COMMAND_FAILED',
        overrides: {
          stageOutcomes: [{ index: 0, exitCode: 3, signal: null, killedBy: 'pipeline-error' }],
        },
      },
      {
        code: 'signal',
        expected: 'COMMAND_TERMINATED',
        overrides: {
          stageOutcomes: [{ index: 0, exitCode: null, signal: 'SIGSEGV', killedBy: 'pipeline-error' }],
        },
      },
      {
        code: 'ENOENT',
        expected: 'BINARY_NOT_FOUND',
        overrides: {
          stageOutcomes: [{ index: 0, exitCode: null, signal: null, killedBy: 'pipeline-error', spawnErrorCode: 'ENOENT' }],
        },
      },
      {
        code: 'EACCES',
        expected: 'BINARY_NOT_EXECUTABLE',
        overrides: {
          stageOutcomes: [{ index: 0, exitCode: null, signal: null, killedBy: 'pipeline-error', spawnErrorCode: 'EACCES' }],
        },
      },
      {
        code: 'ENOEXEC',
        expected: 'BINARY_NOT_EXECUTABLE',
        overrides: {
          stageOutcomes: [{ index: 0, exitCode: null, signal: null, killedBy: 'pipeline-error', spawnErrorCode: 'ENOEXEC' }],
        },
      },
    ];

    for (const testCase of cases) {
      const runner: ProcessRunner = {
        async run(options) {
          return makeRun(options, testCase.overrides);
        },
      };
      const ctx = makeContext(runner);
      const routes = createRouteTable();
      registerHandlers(routes, ctx.deps);
      const payload = { text: 'esearch -db pubmed -query cancer', dryRun: false };
      const err = (await routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(
        payload,
        req(`req_map_${testCase.code}`, payload),
      ).catch((e: unknown) => e)) as NormalizedThrown;
      expect(err.normalized.code, testCase.code).toBe(testCase.expected);
    }
  });

  it('EXEC-11/13/14: output limit, partial output on failure, and exactly one execution', async () => {
    const limitRunner: ProcessRunner = {
      async run(options) {
        return makeRun(options, {
          stdout: Buffer.from('0123456789'),
          stdoutTruncated: true,
          outputLimited: true,
          stageOutcomes: [{ index: 0, exitCode: null, signal: 'SIGTERM', killedBy: 'output-limit' }],
        });
      },
    };
    const limitCtx = makeContext(limitRunner);
    const limitRoutes = createRouteTable();
    registerHandlers(limitRoutes, limitCtx.deps);
    const payload = { text: 'esearch -db pubmed -query cancer', dryRun: false };
    const limitErr = (await limitRoutes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(
      payload,
      req('req_output_limit', payload),
    ).catch((e: unknown) => e)) as NormalizedThrown;
    expect(limitErr.normalized.code).toBe('OUTPUT_LIMIT_EXCEEDED');
    expect(limitErr.normalized.details?.stdoutTruncated).toBe(true);

    let calls = 0;
    const failingRunner: ProcessRunner = {
      async run(options) {
        calls += 1;
        return makeRun(options, {
          stdout: Buffer.from('partial-out'),
          stderr: Buffer.from('some-err'),
          stageOutcomes: [{ index: 0, exitCode: 3, signal: null, killedBy: 'pipeline-error' }],
        });
      },
    };
    const failCtx = makeContext(failingRunner);
    const failRoutes = createRouteTable();
    registerHandlers(failRoutes, failCtx.deps);
    const failErr = (await failRoutes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(
      payload,
      req('req_partial_fail', payload),
    ).catch((e: unknown) => e)) as NormalizedThrown;
    expect(failErr.normalized.code).toBe('COMMAND_FAILED');
    expect(failErr.normalized.retryable).toBe(true);
    expect(String(failErr.normalized.details?.partialStdout)).toContain('partial-out');
    expect(calls).toBe(1);
  });

  it('EXEC-09: command cancel aborts in-flight run and returns CANCELLED', async () => {
    let started!: () => void;
    const startedPromise = new Promise<void>((resolve) => {
      started = resolve;
    });
    const runner: ProcessRunner = {
      run(options) {
        started();
        return new Promise((resolve) => {
          options.signal?.addEventListener('abort', () => {
            resolve(
              makeRun(options, {
                cancelled: true,
                stageOutcomes: [{ index: 0, exitCode: null, signal: 'SIGTERM', killedBy: 'cancel' }],
              }),
            );
          });
        });
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const payload = { text: 'esearch -db pubmed -query cancer', dryRun: false };
    const runPromise = routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(
      payload,
      req('req_cancel_exec', payload),
    );
    await startedPromise;
    const cancelPayload = { targetRequestId: 'req_cancel_exec' };
    const cancelRes = (await routes.get(IPC_REQUEST_CHANNELS.COMMAND_CANCEL)!.handler!(
      cancelPayload,
      req('req_cancel_route', cancelPayload),
    )) as { cancelled: boolean };
    expect(cancelRes.cancelled).toBe(true);
    await expect(runPromise).rejects.toMatchObject({ normalized: { code: 'CANCELLED' } });
    expect(phases(ctx)).toContain('error');
  });

  it('EXEC-10: timeout maps to TIMEOUT and emits progress error', async () => {
    const runner: ProcessRunner = {
      async run(options) {
        return makeRun(options, {
          stdout: Buffer.from('partial'),
          timedOut: true,
          stageOutcomes: [{ index: 0, exitCode: null, signal: 'SIGTERM', killedBy: 'timeout' }],
        });
      },
    };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const payload = { text: 'esearch -db pubmed -query cancer', dryRun: false };
    await expect(
      routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(payload, req('req_timeout001', payload)),
    ).rejects.toMatchObject({ normalized: { code: 'TIMEOUT' } });
    expect(phases(ctx)).toContain('error');
  });

  it('PLAT-04: missing binaries return BINARY_NOT_FOUND with checkedSources and Settings hint without spawning', async () => {
    let spawnCalls = 0;
    const runner: ProcessRunner = {
      async run() {
        spawnCalls += 1;
        throw new Error('runner must not be called');
      },
    };
    const ctx = makeContext(runner, { settings: { binaryDirectory: '/definitely/missing/entrez/dir' } });
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    const payload = { text: 'esearch -db pubmed -query cancer', dryRun: false };
    const err = (await routes.get(IPC_REQUEST_CHANNELS.FREE_RUN)!.handler!(
      payload,
      req('req_missing_bin', payload),
    ).catch((e: unknown) => e)) as NormalizedThrown;
    expect(err.normalized.code).toBe('BINARY_NOT_FOUND');
    expect(err.normalized.details?.tool).toBe('esearch');
    expect(Array.isArray(err.normalized.details?.checkedSources)).toBe(true);
    expect(String(err.normalized.details?.hint)).toMatch(/Settings/i);
    expect(spawnCalls).toBe(0);
  });

  it('EXEC-15: diagnostics lists eight tools (seven Free Command tools and nquire) with source/kind/usable and redacts the home directory', async () => {
    const home = makeTmpDir('entrez-gui-home-');
    const binDir = path.join(home, 'bin');
    const originalHome = process.env.HOME;
    process.env.HOME = home;
    try {
      const fs = await import('node:fs');
      fs.mkdirSync(binDir, { recursive: true });
      for (const tool of ['esearch', 'esummary', 'efetch', 'elink', 'einfo', 'epost', 'xtract', 'nquire']) {
        const file = path.join(binDir, tool);
        fs.writeFileSync(file, '#!/bin/sh\nexit 0\n');
        fs.chmodSync(file, 0o755);
      }
      const ctx = makeContext(makeStaticRunner(''), { binDir, settings: { binaryDirectory: binDir } });
      const routes = createRouteTable();
      registerHandlers(routes, ctx.deps);
      const report = (await routes.get(IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN)!.handler!(
        {},
        req('req_diag00001', {}),
      )) as DiagnosticsReport;
      expect(report.binaries).toHaveLength(8);
      for (const binary of report.binaries) {
        expect(binary.source).toBe('configuredDirectory');
        expect(binary.kind).toBe('script');
        expect(binary.usable).toBe(true);
        expect(binary.path.startsWith('~')).toBe(true);
        expect(binary.path).not.toContain(home);
      }
      expect(report.pathDirectoryCount).toBeGreaterThanOrEqual(0);
      expect(report.issues).toEqual([]);
      expect(JSON.stringify(report)).not.toContain('PATH');
    } finally {
      process.env.HOME = originalHome;
    }
  });
});
