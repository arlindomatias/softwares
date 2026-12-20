import { describe, it, expect, vi, afterEach } from 'vitest';
import { registerHandlers } from '../../src/main/handlers';
import { createRouteTable } from '../../src/main/routes';
import { IPC_REQUEST_CHANNELS } from '../../src/shared/ipc';
import type { ProcessRunner } from '../../src/core/runner/types';
import type { FetchResult } from '../../src/shared/domain';
import type { NormalizedError } from '../../src/shared/errors';
import { cleanupTmpDirs, loadCoreFixture, makeContext, makeRun, makeStaticRunner, req } from './helpers';

vi.mock('electron', () => ({
  dialog: { showSaveDialog: vi.fn(async () => ({ canceled: true, filePath: undefined })) },
}));

const NO_RECORDS = 'NCBI returned no records for this request. Check the IDs and the database.';
const EMPTY_XML =
  '<?xml version="1.0" encoding="UTF-8" ?>\n<!DOCTYPE PubmedArticleSet PUBLIC "-//NLM//DTD PubMedArticle, 1st January 2024//EN" "https://dtd.nlm.nih.gov/ncbi/pubmed/out/pubmed_240101.dtd">\n';

type Thrown = Error & { normalized: NormalizedError };

async function fetchWith(runner: ProcessRunner, payload: Record<string, unknown>): Promise<FetchResult> {
  const ctx = makeContext(runner);
  const routes = createRouteTable();
  registerHandlers(routes, ctx.deps);
  return (await routes.get(IPC_REQUEST_CHANNELS.FETCH_RUN)!.handler!(payload, req('req_fetch_res01', payload))) as FetchResult;
}

describe('fetch results', () => {
  afterEach(() => cleanupTmpDirs());

  it('FETCH: abstract output that is only numbering returns a normal result with a warning', async () => {
    const res = await fetchWith(makeStaticRunner('1. \n'), { db: 'pubmed', ids: ['999999999'], format: 'abstract' });
    expect(res.warnings).toEqual([NO_RECORDS]);
    expect(res.records).toEqual([]);
    expect(res.totalRecords).toBe(0);
    expect(res.parser.recordCount).toBe(0);
    expect(res.raw.stdout).toBe('1. \n');
  });

  it('FETCH: empty and whitespace-only stdout from a successful run returns the warning', async () => {
    for (const stdout of ['', '  \n\n']) {
      const res = await fetchWith(makeStaticRunner(stdout), { db: 'pubmed', ids: ['999999999'], format: 'fasta' });
      expect(res.warnings).toEqual([NO_RECORDS]);
      expect(res.records).toEqual([]);
    }
  });

  it('FETCH: a record-less XML document returns the warning, not INVALID_XML', async () => {
    const res = await fetchWith(makeStaticRunner(EMPTY_XML), { db: 'pubmed', ids: ['999999999'], format: 'xml' });
    expect(res.warnings).toEqual([NO_RECORDS]);
    expect(res.records).toEqual([]);
    expect(res.totalRecords).toBe(0);
  });

  it('FETCH: truly malformed XML still fails with INVALID_XML', async () => {
    await expect(fetchWith(makeStaticRunner('<PubmedArticleSet><PubmedArticle></PubmedArticleSet>'), { db: 'pubmed', ids: ['1'], format: 'xml' }))
      .rejects.toSatisfy((e: Error & { code?: string }) => e.code === 'INVALID_XML');
  });

  it('FETCH: a non-zero exit stays an error even with empty stdout', async () => {
    const runner: ProcessRunner = {
      async run(options) {
        return makeRun(options, {
          stderr: Buffer.from('EMPTY RESULT\nQUERY FAILURE\n'),
          stageOutcomes: options.stages.map((s) => ({ index: s.index, exitCode: 1, signal: null, killedBy: 'none' as const })),
        });
      },
    };
    await expect(fetchWith(runner, { db: 'pubmed', ids: ['999999999'], format: 'medline' })).rejects.toSatisfy(
      (e: Thrown) => e.normalized.code === 'COMMAND_FAILED',
    );
  });

  it('FETCH: output with real content is never flagged', async () => {
    const res = await fetchWith(makeStaticRunner(loadCoreFixture('efetch.fasta.txt')), { db: 'nuccore', ids: ['1', '2'], format: 'fasta' });
    expect(res.warnings).toEqual([]);
    expect(res.totalRecords).toBe(2);
    const gb = await fetchWith(makeStaticRunner(loadCoreFixture('efetch.genbank.txt')), { db: 'nuccore', ids: ['1', '2'], format: 'gb' });
    expect(gb.warnings).toEqual([]);
    expect(gb.totalRecords).toBe(2);
    const abs = await fetchWith(makeStaticRunner('1. Some Journal. 2024.\n\nTitle.\n'), { db: 'pubmed', ids: ['1'], format: 'abstract' });
    expect(abs.warnings).toEqual([]);
  });

  it('FETCH: names the requested IDs missing from a PubMed XML result', async () => {
    const res = await fetchWith(makeStaticRunner(loadCoreFixture('efetch.pubmed.xml')), { db: 'pubmed', ids: ['12345', '999999999', '888888888'], format: 'xml' });
    expect(res.records).toHaveLength(1);
    expect(res.warnings).toEqual(['NCBI returned no record for 2 requested IDs: 999999999, 888888888.']);
  });

  it('FETCH: adds no missing-ID warning when every requested ID is present', async () => {
    const res = await fetchWith(makeStaticRunner(loadCoreFixture('efetch.pubmed.xml')), { db: 'pubmed', ids: ['12345'], format: 'xml' });
    expect(res.warnings).toEqual([]);
  });

  it('FETCH: names at most 10 missing IDs', async () => {
    const ids = ['12345', ...Array.from({ length: 12 }, (_, i) => String(900000001 + i))];
    const res = await fetchWith(makeStaticRunner(loadCoreFixture('efetch.pubmed.xml')), { db: 'pubmed', ids, format: 'xml', retmax: 100 });
    expect(res.warnings).toHaveLength(1);
    expect(res.warnings[0]).toBe(
      'NCBI returned no record for 12 requested IDs: 900000001, 900000002, 900000003, 900000004, 900000005, 900000006, 900000007, 900000008, 900000009, 900000010 and 2 more.',
    );
  });

  it('FETCH: does not check missing IDs for other formats or databases', async () => {
    const other = await fetchWith(makeStaticRunner(loadCoreFixture('efetch.insdseq.xml')), { db: 'nuccore', ids: ['1', '2', '3'], format: 'gbc' });
    expect(other.warnings.filter((w) => w.includes('requested ID'))).toEqual([]);
    const txt = await fetchWith(makeStaticRunner('1. Title\n'), { db: 'pubmed', ids: ['1', '2'], format: 'abstract' });
    expect(txt.warnings).toEqual([]);
  });
});
