// Search handler integration (SEARCH-04..07, ADR-008): one nquire ESearch
// request, one esummary per page, whole-search cancellation and deadline.
// A scripted runner stands in for the tools; nothing reaches the network.

import { describe, it, expect, vi, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { registerHandlers } from '../../src/main/handlers';
import { createRouteTable } from '../../src/main/routes';
import { handleMessage } from '../../src/main/ipc';
import { IPC_REQUEST_CHANNELS, IPC_EVENT_CHANNELS } from '../../src/shared/ipc';
import type { ProcessRunner, ProcessRunOptions, ProcessRunResult } from '../../src/core/runner/types';
import type { SearchPayload, SearchResult } from '../../src/shared/domain';
import type { CommandProgress } from '../../src/shared/app';
import type { IpcResult, NormalizedError } from '../../src/shared/errors';
import type { FreeCommandRunResult } from '../../src/shared/free-command';
import { cleanupTmpDirs, loadCoreFixture, makeContext, makeRun, makeSecrets, makeTmpDir, req } from './helpers';

vi.mock('electron', () => ({
  dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) },
}));

type Thrown = Error & { normalized: NormalizedError & { details?: Record<string, unknown> } };
type StepResult = Partial<ProcessRunResult> & { stdoutText?: string };
type Script = Record<string, (options: ProcessRunOptions, argv: string[]) => StepResult | Promise<StepResult>>;

const tool = (options: ProcessRunOptions): string =>
  path.basename(String(options.stages[options.stages.length - 1].command.argv[0]));
const argvOf = (options: ProcessRunOptions, index = options.stages.length - 1): string[] =>
  options.stages[index].command.argv.map(String).slice(1);

interface Harness {
  calls: ProcessRunOptions[];
  routes: ReturnType<typeof createRouteTable>;
  ctx: ReturnType<typeof makeContext>;
  search: (payload: Partial<SearchPayload>, id?: string) => Promise<SearchResult>;
  searchError: (payload: Partial<SearchPayload>, id?: string) => Promise<Thrown>;
}

function harness(script: Script, contextOptions: Parameters<typeof makeContext>[1] = {}): Harness {
  const calls: ProcessRunOptions[] = [];
  const runner: ProcessRunner = {
    async run(options) {
      calls.push(options);
      const step = script[tool(options)];
      if (!step) throw new Error(`unexpected tool: ${tool(options)}`);
      const { stdoutText, ...overrides } = await step(options, argvOf(options));
      return makeRun(options, { ...(stdoutText !== undefined ? { stdout: Buffer.from(stdoutText) } : {}), ...overrides });
    },
  };
  const ctx = makeContext(runner, contextOptions);
  const routes = createRouteTable();
  registerHandlers(routes, ctx.deps);
  const run = routes.get(IPC_REQUEST_CHANNELS.SEARCH_RUN)!.handler!;
  let n = 0;
  const full = (payload: Partial<SearchPayload>): SearchPayload => ({ db: 'pubmed', term: 'cancer', ...payload });
  return {
    calls,
    routes,
    ctx,
    search: async (payload, id) => {
      n += 1;
      const p = full(payload);
      return (await run(p, req(id ?? `req_search_${n}_xx`, p))) as SearchResult;
    },
    searchError: async (payload, id) => {
      n += 1;
      const p = full(payload);
      return (await run(p, req(id ?? `req_search_${n}_er`, p)).catch((e: unknown) => e)) as Thrown;
    },
  };
}

const NQUIRE = loadCoreFixture('esearch.nquire.xml');
const SUMMARY = loadCoreFixture('esummary.pubmed.xml');
const okScript = (): Script => ({ nquire: () => ({ stdoutText: NQUIRE }), esummary: () => ({ stdoutText: SUMMARY }) });

function idsXml(ids: string[], extra = ''): string {
  return `<eSearchResult><Count>${ids.length}</Count><RetMax>${ids.length}</RetMax><RetStart>0</RetStart>${extra}<IdList>${ids
    .map((id) => `<Id>${id}</Id>`)
    .join('')}</IdList><QueryTranslation>x</QueryTranslation></eSearchResult>`;
}

afterEach(() => {
  cleanupTmpDirs();
});

describe('SEARCH-04: one nquire call returns the page in NCBI order', () => {
  it('runs exactly nquire then esummary, with the exact argv, and keeps the ESearch XML as raw output', async () => {
    const h = harness(okScript());
    const res = await h.search({ retstart: 40, retmax: 20, sort: 'pub date', datetype: 'pdat', mindate: '2014/10', maxdate: '2014/10' });

    expect(h.calls.map((c) => c.stages.map((s) => path.basename(String(s.command.argv[0]))))).toEqual([['nquire'], ['esummary']]);
    expect(argvOf(h.calls[0])).toEqual([
      '-url', 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/', 'esearch.fcgi',
      '-db', 'pubmed', '-term', 'cancer', '-retstart', '40', '-retmax', '20',
      '-sort', 'pub_date', '-datetype', 'pdat', '-mindate', '2014/10', '-maxdate', '2014/10',
    ]);
    expect(argvOf(h.calls[1])).toEqual(['-db', 'pubmed', '-id', '12345,67890']);
    expect(res.raw.stdout).toBe(NQUIRE);
    expect(res.raw.stdout).toContain('<eSearchResult>');
    expect(res.ids).toEqual(['12345', '67890']);
  });

  it('keeps the order of the IDs NCBI returned (no numeric sort) and orders records the same way', async () => {
    const h = harness({
      nquire: () => ({ stdoutText: idsXml(['67890', '12345']) }),
      esummary: () => ({ stdoutText: SUMMARY }), // documents arrive in the other order
    });
    const res = await h.search({ sort: 'Author' });
    expect(res.ids).toEqual(['67890', '12345']);
    expect(res.records?.map((r) => r.uid)).toEqual(['67890', '12345']);
    expect(argvOf(h.calls[1])).toEqual(['-db', 'pubmed', '-id', '67890,12345']);
    expect(argvOf(h.calls[0])).toContain('Author');
  });

  it('maps Journal to JournalName on PubMed and passes retired sorts through so NCBI warns', async () => {
    const h = harness({
      nquire: (_o, argv) => ({ stdoutText: argv.includes('Title') ? loadCoreFixture('esearch.nquire.sort-ignored.xml') : NQUIRE }),
      esummary: () => ({ stdoutText: SUMMARY }),
    });
    await h.search({ sort: 'Journal' });
    expect(argvOf(h.calls[0]).slice(argvOf(h.calls[0]).indexOf('-sort'), argvOf(h.calls[0]).indexOf('-sort') + 2)).toEqual(['-sort', 'JournalName']);
    const res = await h.search({ sort: 'Title' });
    expect(res.warnings).toContain("NCBI: Unknown sort schema 'title' ignored");
  });

  it('escapes a leading minus, strips accents, and rejects characters it cannot send before running anything', async () => {
    const h = harness(okScript());
    await h.search({ term: '-asthma café' });
    expect(argvOf(h.calls[0])[argvOf(h.calls[0]).indexOf('-term') + 1]).toBe('\\-asthma cafe');

    const before = h.calls.length;
    const err = await h.searchError({ term: '癌' });
    expect(err.normalized.code).toBe('VALIDATION_ERROR');
    expect(err.normalized.stage).toBe('validation');
    expect(err.normalized.message).toMatch(/cannot send/);
    expect(h.calls).toHaveLength(before);
  });

  it('never puts the API key or email in argv; they travel only in the environment overlay', async () => {
    const h = harness(okScript(), { secrets: makeSecrets({ apiKey: 'SENTINEL_KEY_9', email: 'sentinel9@example.invalid' }) });
    await h.search({});
    for (const call of h.calls) {
      for (const stage of call.stages) {
        expect(stage.command.argv.join(' ')).not.toContain('SENTINEL_KEY_9');
        expect(stage.command.argv.join(' ')).not.toContain('sentinel9@example.invalid');
        expect(stage.command.env).toMatchObject({ NCBI_API_KEY: 'SENTINEL_KEY_9', EMAIL: 'sentinel9@example.invalid' });
      }
    }
  });

  it('reports a successful empty search with NCBI warnings and no summary call', async () => {
    const h = harness({ nquire: () => ({ stdoutText: loadCoreFixture('esearch.nquire.empty.xml') }) });
    const res = await h.search({ term: 'zzzqqqxx' });
    expect(res.count).toBe(0);
    expect(res.ids).toEqual([]);
    expect(res.records).toBeUndefined();
    expect(res.warnings).toEqual(['NCBI PhraseNotFound: zzzqqqxx', 'NCBI: No items found.']);
    expect(h.calls).toHaveLength(1);
  });

  it('keeps an invalid database as an upstream error, not an empty result', async () => {
    const h = harness({ nquire: () => ({ stdoutText: loadCoreFixture('esearch.nquire.invalid-db.xml') }) });
    const err = await h.searchError({ db: 'nosuchdb' });
    expect(err.normalized.code).toBe('UPSTREAM_ERROR');
    expect(err.normalized.message).toBe('Invalid db name specified: nosuchdb');
    expect(err.normalized.stage).toBe('parse');
  });

  it('surfaces the PubMed 9,999-record restriction message and returns the clamped page', async () => {
    const h = harness({
      nquire: () => ({ stdoutText: loadCoreFixture('esearch.nquire.restricted.xml') }),
      esummary: () => ({ stdoutText: SUMMARY }),
    });
    const res = await h.search({ retstart: 9998, retmax: 5 });
    expect(res.retstart).toBe(9998);
    expect(res.ids).toEqual(['12345']);
    expect(res.warnings).toContain('NCBI: Restrictions achieved. start and count adjusted to 9998, 1');
  });

  it('asks nquire for the session only when useHistory is set, and keeps the session it returns', async () => {
    const h = harness({
      // Like NCBI, the fake answers with a session only when asked.
      nquire: (_o, argv) => ({ stdoutText: argv.includes('-usehistory') ? NQUIRE : loadCoreFixture('esearch.nquire.nohistory.xml') }),
      esummary: () => ({ stdoutText: SUMMARY }),
    });
    const without = await h.search({});
    expect(argvOf(h.calls[0])).not.toContain('-usehistory');
    expect(without.webEnv).toBeUndefined();

    const withHistory = await h.search({ useHistory: true });
    expect(argvOf(h.calls[2]).slice(-2)).toEqual(['-usehistory', 'y']);
    expect(withHistory.webEnv).toBe('MCID_abc123');
    expect(withHistory.queryKey).toBe(1);
    // nquire + esummary only: no esearch | efetch | epost pipeline.
    expect(h.calls.slice(2).map((c) => c.stages.length)).toEqual([1, 1]);
  });

  it('builds the session with esearch | efetch | epost for a PubMed result above 9,999 records', async () => {
    const big = loadCoreFixture('esearch.nquire.xml').replace('<Count>2</Count>', '<Count>25000</Count>');
    const epost = '<ENTREZ_DIRECT><Db>pubmed</Db><WebEnv>MCID_epost_big</WebEnv><QueryKey>3</QueryKey><Count>25000</Count></ENTREZ_DIRECT>';
    const h = harness({
      nquire: () => ({ stdoutText: big }),
      esummary: () => ({ stdoutText: SUMMARY }),
      epost: () => ({ stdoutText: epost }),
    });
    const res = await h.search({ useHistory: true });
    expect(h.calls.map((c) => c.stages.map((s) => path.basename(String(s.command.argv[0]))))).toEqual([
      ['nquire'], ['esummary'], ['esearch', 'efetch', 'epost'],
    ]);
    expect(argvOf(h.calls[2], 1)).toEqual(['-db', 'pubmed', '-format', 'uid']);
    expect(res.count).toBe(25000);
    // The capped session NCBI returned with the request is not used.
    expect(res.webEnv).toBe('MCID_epost_big');
    expect(res.queryKey).toBe(3);
  });

  it('does not use the 9,999 rule for other databases', async () => {
    const big = loadCoreFixture('esearch.nquire.xml').replace('<Count>2</Count>', '<Count>25000</Count>');
    const h = harness({ nquire: () => ({ stdoutText: big }), esummary: () => ({ stdoutText: SUMMARY }) });
    const res = await h.search({ db: 'gene', useHistory: true });
    expect(h.calls).toHaveLength(2);
    expect(res.webEnv).toBe('MCID_abc123');
  });

  it('sends an existing session as -WebEnv and -query_key', async () => {
    const h = harness(okScript());
    await h.search({ webEnv: 'MCID_prev', queryKey: 4 });
    expect(argvOf(h.calls[0]).slice(-4)).toEqual(['-WebEnv', 'MCID_prev', '-query_key', '4']);
  });

  it('shows the nquire step and the esummary step in the preview, in order', async () => {
    const h = harness(okScript());
    const res = await h.search({});
    expect(res.preview.stages.map((s) => s.tool)).toEqual(['nquire', 'esummary']);
    expect(res.preview.display.split('\n')).toHaveLength(2);
    expect(res.preview.display.split('\n')[0]).toMatch(/^nquire -url https:\/\/eutils\.ncbi\.nlm\.nih\.gov\/entrez\/eutils\/ esearch\.fcgi -db pubmed -term cancer/);
    expect(res.preview.display.split('\n')[1]).toBe('esummary -db pubmed -id 12345,67890');
    expect(res.execution.stageOutcomes.map((o) => o.index)).toEqual([0, 1]);
  });

  it('returns a normal binary-not-found error when nquire is missing', async () => {
    const binDir = makeTmpDir('entrez-gui-it-nonq-');
    for (const name of ['esearch', 'efetch', 'esummary', 'elink', 'einfo', 'epost', 'xtract']) {
      fs.writeFileSync(path.join(binDir, name), '#!/bin/sh\nexit 0\n');
      fs.chmodSync(path.join(binDir, name), 0o755);
    }
    const h = harness(okScript(), { binDir, settings: { binaryDirectory: binDir } });
    const err = await h.searchError({});
    expect(err.normalized.code).toBe('BINARY_NOT_FOUND');
    expect(err.normalized.stage).toBe('discovery');
    expect(err.normalized.details?.tool).toBe('nquire');
    expect(h.calls).toHaveLength(0);
  });

  it('treats non-ESearch output as an error instead of an empty result', async () => {
    const h = harness({ nquire: () => ({ stdoutText: '<html>Gateway timeout</html>' }) });
    const err = await h.searchError({});
    expect(err.normalized.code).toBe('INVALID_XML');
    const rate = harness({ nquire: () => ({ stdoutText: '{"error":"API rate limit exceeded"}' }) });
    expect((await rate.searchError({})).normalized.code).toBe('RATE_LIMITED');
  });

  it('does not mistake a searched phrase such as "rate limit" for an upstream rate-limit error', async () => {
    const xml = idsXml(['12345']).replace('<QueryTranslation>x', '<QueryTranslation>"rate limit"[All Fields]');
    const h = harness({ nquire: () => ({ stdoutText: xml }), esummary: () => ({ stdoutText: SUMMARY }) });
    const res = await h.search({ term: 'rate limit' });
    expect(res.queryTranslation).toBe('"rate limit"[All Fields]');
  });
});

describe('SEARCH-05: summaries supply title, authors, and year; failures keep the IDs', () => {
  it('extracts title, authors, and year from the documents', async () => {
    const h = harness(okScript());
    const res = await h.search({});
    expect(res.records).toEqual([
      { uid: '12345', title: 'Cancer & asthma: a cohort study.', authors: ['Athlin \u00c5', 'Smith J', 'Doe A', 'Roe B'], year: '2014' },
      { uid: '67890', title: 'Second example study.', authors: ['Lee K'], year: '2013' },
    ]);
    expect(res.warnings).toEqual([]);
  });

  it('uses Description for a gene and omits authors and year', async () => {
    const h = harness({ nquire: () => ({ stdoutText: idsXml(['672']) }), esummary: () => ({ stdoutText: loadCoreFixture('esummary.gene.xml') }) });
    const res = await h.search({ db: 'gene' });
    expect(res.records).toEqual([{ uid: '672', title: 'BRCA1 DNA repair associated' }]);
  });

  it('passes the database to the parser: a taxonomy page shows the ScientificName', async () => {
    const h = harness({ nquire: () => ({ stdoutText: idsXml(['2813598']) }), esummary: () => ({ stdoutText: loadCoreFixture('esummary.taxonomy.xml') }) });
    const res = await h.search({ db: 'Taxonomy' });
    expect(res.records).toEqual([{ uid: '2813598', title: 'unclassified Homo' }]);
    expect(res.warnings).toEqual([]);
  });

  const failures: Array<{ name: string; step: StepResult; text: RegExp }> = [
    { name: 'a non-zero exit', step: { stdoutText: 'partial', stageOutcomes: [{ index: 0, exitCode: 2, signal: null, killedBy: 'pipeline-error' }] }, text: /esummary failed \(Command failed with exit code 2\)/ },
    { name: 'a spawn error', step: { stageOutcomes: [{ index: 0, exitCode: null, signal: null, killedBy: 'pipeline-error', spawnErrorCode: 'EACCES' }] }, text: /esummary failed \(Binary not executable\)/ },
    { name: 'an upstream error', step: { stdoutText: '<ERROR>Backend failed to complete the request</ERROR>' }, text: /esummary reported an error/ },
    { name: 'invalid XML', step: { stdoutText: '<DocumentSummarySet><DocumentSummary>' }, text: /unavailable/ },
    { name: 'a document set that does not match the page', step: { stdoutText: loadCoreFixture('esummary.gene.xml') }, text: /summaries cover 1 of 2 IDs/ },
    { name: 'output over the limit', step: { stdoutText: SUMMARY, stdoutTruncated: true }, text: /exceeded the output limit/ },
  ];
  for (const failure of failures) {
    it(`keeps the IDs and adds a warning after ${failure.name}`, async () => {
      const h = harness({ nquire: () => ({ stdoutText: NQUIRE }), esummary: () => failure.step });
      const res = await h.search({});
      expect(res.ids).toEqual(['12345', '67890']);
      expect(res.records).toBeUndefined();
      expect(res.count).toBe(2);
      expect(res.warnings.some((w) => failure.text.test(w))).toBe(true);
      expect(res.warnings.every((w) => w.length <= 256)).toBe(true);
    });
  }

  it('keeps the IDs when esummary cannot be found', async () => {
    const binDir = makeTmpDir('entrez-gui-it-noes-');
    for (const name of ['esearch', 'efetch', 'elink', 'einfo', 'epost', 'xtract', 'nquire']) {
      fs.writeFileSync(path.join(binDir, name), '#!/bin/sh\nexit 0\n');
      fs.chmodSync(path.join(binDir, name), 0o755);
    }
    const h = harness({ nquire: () => ({ stdoutText: NQUIRE }) }, { binDir, settings: { binaryDirectory: binDir } });
    const res = await h.search({});
    expect(res.ids).toEqual(['12345', '67890']);
    expect(res.warnings.join(' ')).toMatch(/esummary could not start/);
  });

  it('redacts secrets in the summary text before it reaches the result', async () => {
    const leaky = SUMMARY.replace('Cancer &amp; asthma: a cohort study.', 'key SENTINEL_KEY_7');
    const h = harness({ nquire: () => ({ stdoutText: NQUIRE }), esummary: () => ({ stdoutText: leaky }) }, { secrets: makeSecrets({ apiKey: 'SENTINEL_KEY_7' }) });
    const res = await h.search({});
    expect(JSON.stringify(res)).not.toContain('SENTINEL_KEY_7');
    expect(res.records?.[0].title).toContain('[REDACTED_SECRET]');
  });

  it('skips summaries above 100 IDs, returns the IDs, and says so', async () => {
    const ids = Array.from({ length: 150 }, (_, i) => String(1000 + i));
    const h = harness({ nquire: () => ({ stdoutText: idsXml(ids) }) });
    const res = await h.search({ retmax: 150 });
    expect(res.ids).toHaveLength(150);
    expect(res.records).toBeUndefined();
    expect(h.calls).toHaveLength(1);
    expect(res.warnings.join(' ')).toMatch(/more than 100/);
  });

  it('asks for summaries at exactly 100 IDs', async () => {
    const ids = Array.from({ length: 100 }, (_, i) => String(1000 + i));
    const docs = ids.map((id) => `<DocumentSummary><Id>${id}</Id><Title>t${id}</Title></DocumentSummary>`).join('');
    const h = harness({ nquire: () => ({ stdoutText: idsXml(ids) }), esummary: () => ({ stdoutText: `<DocumentSummarySet>${docs}</DocumentSummarySet>` }) });
    const res = await h.search({ retmax: 100 });
    expect(res.records).toHaveLength(100);
    expect(argvOf(h.calls[1])[3]).toBe(ids.join(','));
  });
});

describe('SEARCH-07: cancellation and the timeout cover every step', () => {
  const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

  /** A step that takes `ms`, stops at the step timeout, and stops when the signal aborts. */
  function slow(options: ProcessRunOptions, ms: number, stdoutText: string): Promise<ProcessRunResult> {
    return new Promise((resolve) => {
      const limit = options.timeoutMs ?? Number.POSITIVE_INFINITY;
      const finish = (kind: 'ok' | 'timeout' | 'cancel') => {
        clearTimeout(timer);
        options.signal?.removeEventListener('abort', onAbort);
        const killedBy = kind === 'ok' ? 'none' : kind;
        resolve(makeRun(options, {
          stdout: kind === 'ok' ? Buffer.from(stdoutText) : Buffer.alloc(0),
          timedOut: kind === 'timeout',
          cancelled: kind === 'cancel',
          stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: kind === 'ok' ? 0 : null, signal: null, killedBy })),
        }));
      };
      const onAbort = () => finish('cancel');
      const timer = setTimeout(() => finish(ms > limit ? 'timeout' : 'ok'), Math.min(ms, limit));
      if (options.signal?.aborted) onAbort();
      else options.signal?.addEventListener('abort', onAbort, { once: true });
    });
  }

  it('uses one AbortController and a shrinking timeout for all steps', async () => {
    const seen: Array<{ signal: AbortSignal | undefined; timeoutMs: number | undefined }> = [];
    const h = harness({
      nquire: (o) => { seen.push({ signal: o.signal, timeoutMs: o.timeoutMs }); return slow(o, 150, NQUIRE); },
      esummary: (o) => { seen.push({ signal: o.signal, timeoutMs: o.timeoutMs }); return slow(o, 10, SUMMARY); },
    });
    await h.search({ timeoutMs: 5000 });
    expect(seen).toHaveLength(2);
    expect(seen[0].signal).toBeDefined();
    expect(seen[1].signal).toBe(seen[0].signal);
    expect(seen[0].timeoutMs).toBeLessThanOrEqual(5000);
    expect(seen[1].timeoutMs).toBeLessThan((seen[0].timeoutMs as number) - 100);
  });

  it('times out the whole search when the steps together exceed the timeout, even though each is shorter', async () => {
    const h = harness({
      nquire: (o) => slow(o, 600, NQUIRE),
      esummary: (o) => slow(o, 600, SUMMARY),
    });
    const started = Date.now();
    const err = await h.searchError({ timeoutMs: 1000 });
    expect(err.normalized.code).toBe('TIMEOUT');
    expect(err.normalized.retryable).toBe(true);
    expect(Date.now() - started).toBeLessThan(1500);
    expect(h.calls).toHaveLength(2);
  });

  it('times out in the gap between steps without starting the next step', async () => {
    const h = harness({
      nquire: async (o) => { const r = await slow(o, 5, NQUIRE); await sleep(1100); return r; },
      esummary: () => ({ stdoutText: SUMMARY }),
    });
    const err = await h.searchError({ timeoutMs: 1000 });
    expect(err.normalized.code).toBe('TIMEOUT');
    expect(h.calls).toHaveLength(1);
  });

  it('cancels in the gap between steps: the next step never starts', async () => {
    const h = harness({
      nquire: async (o) => {
        const r = await slow(o, 5, NQUIRE);
        const cancel = h.routes.get(IPC_REQUEST_CHANNELS.COMMAND_CANCEL)!.handler!;
        expect(await cancel({ targetRequestId: 'req_cancel_gap1' }, req('req_cancel_gap2', { targetRequestId: 'req_cancel_gap1' }))).toEqual({ cancelled: true });
        return r;
      },
      esummary: () => ({ stdoutText: SUMMARY }),
    });
    const err = await h.searchError({}, 'req_cancel_gap1');
    expect(err.normalized.code).toBe('CANCELLED');
    expect(h.calls).toHaveLength(1);
    const seen = h.ctx.sentMessages.filter((m) => m.channel === IPC_EVENT_CHANNELS.COMMAND_PROGRESS).map((m) => (m.payload as CommandProgress).phase);
    expect(seen).toContain('error');
    expect(seen).not.toContain('done');
  });

  it('cancels during the summary step with CANCELLED, not with a warning', async () => {
    const h = harness({
      nquire: (o) => slow(o, 5, NQUIRE),
      esummary: (o) => {
        setTimeout(() => {
          void h.routes.get(IPC_REQUEST_CHANNELS.COMMAND_CANCEL)!.handler!({ targetRequestId: 'req_cancel_mid1' }, req('req_cancel_mid2', { targetRequestId: 'req_cancel_mid1' }));
        }, 30);
        return slow(o, 5000, SUMMARY);
      },
    });
    const err = await h.searchError({ timeoutMs: 10_000 }, 'req_cancel_mid1');
    expect(err.normalized.code).toBe('CANCELLED');
    expect(err.normalized.retryable).toBe(false);
  });

  it('cancels during the first step', async () => {
    const h = harness({
      nquire: (o) => {
        setTimeout(() => {
          void h.routes.get(IPC_REQUEST_CHANNELS.COMMAND_CANCEL)!.handler!({ targetRequestId: 'req_cancel_one1' }, req('req_cancel_one2', { targetRequestId: 'req_cancel_one1' }));
        }, 30);
        return slow(o, 5000, NQUIRE);
      },
    });
    const err = await h.searchError({ timeoutMs: 10_000 }, 'req_cancel_one1');
    expect(err.normalized.code).toBe('CANCELLED');
    expect(h.calls).toHaveLength(1);
  });

  it('times out during the history pipeline after the first steps used part of the budget', async () => {
    const big = loadCoreFixture('esearch.nquire.xml').replace('<Count>2</Count>', '<Count>25000</Count>');
    const h = harness({
      nquire: (o) => slow(o, 400, big),
      esummary: (o) => slow(o, 300, SUMMARY),
      epost: (o) => slow(o, 600, '<ENTREZ_DIRECT><WebEnv>W</WebEnv><QueryKey>1</QueryKey></ENTREZ_DIRECT>'),
    });
    const err = await h.searchError({ timeoutMs: 1000, useHistory: true });
    expect(err.normalized.code).toBe('TIMEOUT');
    expect(h.calls).toHaveLength(3);
  });

  it('a finished search leaves nothing to cancel, and other operations keep their own cancellation', async () => {
    const h = harness(okScript());
    await h.search({}, 'req_done_search1');
    const cancel = h.routes.get(IPC_REQUEST_CHANNELS.COMMAND_CANCEL)!.handler!;
    expect(await cancel({ targetRequestId: 'req_done_search1' }, req('req_done_search2', { targetRequestId: 'req_done_search1' }))).toEqual({ cancelled: false });
  });
});

describe('SEARCH-06: nquire is internal to Search', () => {
  it('Free Command rejects nquire with FORBIDDEN_EXECUTABLE through the IPC route, as a first or later stage, without running anything', async () => {
    let runs = 0;
    const runner: ProcessRunner = { async run(options) { runs += 1; return makeRun(options); } };
    const ctx = makeContext(runner);
    const routes = createRouteTable();
    registerHandlers(routes, ctx.deps);
    for (const text of [
      'nquire -url https://example.com esearch.fcgi -db pubmed -term x',
      'esearch -db pubmed -query cancer | nquire -url https://example.com',
      'nquire',
    ]) {
      for (const dryRun of [true, false]) {
        const result = (await handleMessage(IPC_REQUEST_CHANNELS.FREE_RUN, req('req_free_nq_01', { text, dryRun }), routes)) as IpcResult<FreeCommandRunResult>;
        expect(result.ok, text).toBe(false);
        if (!result.ok) {
          expect(result.error.code).toBe('FORBIDDEN_EXECUTABLE');
          expect(result.error.details).toMatchObject({ reason: 'UNKNOWN_EXECUTABLE' });
        }
      }
      const preview = (await handleMessage(IPC_REQUEST_CHANNELS.FREE_PREVIEW, req('req_free_nq_02', { text }), routes)) as IpcResult<unknown>;
      expect(preview.ok).toBe(false);
      if (!preview.ok) expect(preview.error.code).toBe('FORBIDDEN_EXECUTABLE');
    }
    expect(runs).toBe(0);
  });
});
