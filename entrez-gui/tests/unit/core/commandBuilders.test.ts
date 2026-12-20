import { describe, it, expect } from 'vitest';
import {
  buildSummaryPlan, buildFetchPlan, buildLinksPlan, buildEpostPlan, buildEinfoPlan, buildHistoryMessage,
  buildSearchNquirePlan, buildSearchSummaryPlan, buildSearchHistoryPlan, prepareNquireTerm, mapNquireSort,
  SearchTermError, NQUIRE_EUTILS_URL,
} from '../../../src/core/commands/builders';

describe('command builders', () => {
  it('builds one nquire ESearch request with exact paging, sort, and date argv', () => {
    const payload = { db: 'PubMed', term: 'cancer', retstart: 10, retmax: 5, useHistory: true, sort: 'pub date' as const, datetype: 'pdat' as const, mindate: '2014/10', maxdate: '2014/11' };
    const plan = buildSearchNquirePlan(payload, { useHistory: true });
    expect(plan.stages).toHaveLength(1);
    expect(plan.stages[0].tool).toBe('nquire');
    expect(plan.stages[0].stdin).toBeUndefined();
    expect(plan.stages[0].argv).toEqual([
      'nquire', '-url', 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/', 'esearch.fcgi',
      '-db', 'pubmed', '-term', 'cancer', '-retstart', '10', '-retmax', '5',
      '-sort', 'pub_date', '-datetype', 'pdat', '-mindate', '2014/10', '-maxdate', '2014/11', '-usehistory', 'y',
    ]);
  });

  it('defaults paging, omits optional flags, and never puts secrets in argv', () => {
    const plan = buildSearchNquirePlan({ db: 'gene', term: 'BRCA1' });
    expect(plan.stages[0].argv).toEqual([
      'nquire', '-url', NQUIRE_EUTILS_URL, 'esearch.fcgi', '-db', 'gene', '-term', 'BRCA1', '-retstart', '0', '-retmax', '20',
    ]);
    const joined = plan.stages[0].argv.join(' ').toLowerCase();
    expect(joined).not.toContain('api_key');
    expect(joined).not.toContain('email');
  });

  it('keeps the URL constant whatever the payload carries', () => {
    const hostile = { db: 'pubmed', term: 'http://evil.example/ -url http://evil.example', sort: 'default' as const } as Parameters<typeof buildSearchNquirePlan>[0];
    const argv = buildSearchNquirePlan(hostile).stages[0].argv;
    expect(argv.slice(0, 4)).toEqual(['nquire', '-url', NQUIRE_EUTILS_URL, 'esearch.fcgi']);
    expect(argv.filter((a) => a === '-url')).toHaveLength(1);
  });

  it('passes an existing history session as -WebEnv and -query_key', () => {
    const argv = buildSearchNquirePlan({ db: 'pubmed', term: 'cancer', webEnv: 'MCID_1', queryKey: 2 }).stages[0].argv;
    expect(argv.slice(-4)).toEqual(['-WebEnv', 'MCID_1', '-query_key', '2']);
  });

  it('maps sort values for NCBI', () => {
    expect(mapNquireSort('pubmed', undefined)).toBeUndefined();
    expect(mapNquireSort('pubmed', 'default')).toBeUndefined();
    expect(mapNquireSort('pubmed', 'relevance')).toBe('relevance');
    expect(mapNquireSort('pubmed', 'pub date')).toBe('pub_date');
    expect(mapNquireSort('pubmed', 'Author')).toBe('Author');
    expect(mapNquireSort('PubMed', 'Journal')).toBe('JournalName');
    expect(mapNquireSort('gene', 'Journal')).toBe('Journal');
    // Ignored by NCBI (which says so); kept so old saved searches still run.
    expect(mapNquireSort('pubmed', 'Title')).toBe('Title');
    expect(mapNquireSort('pubmed', 'Volume')).toBe('Volume');
  });

  it('escapes a leading minus or backslash in the term and strips accents', () => {
    expect(prepareNquireTerm('asthma')).toBe('asthma');
    expect(prepareNquireTerm('-asthma')).toBe('\\-asthma');
    expect(prepareNquireTerm('\\asthma')).toBe('\\\\asthma');
    expect(prepareNquireTerm('  café AND São Paulo ')).toBe('cafe AND Sao Paulo');
    expect(prepareNquireTerm('a-b')).toBe('a-b');
  });

  it('rejects terms that stay non-ASCII after accents are removed', () => {
    expect(() => prepareNquireTerm('癌 cancer')).toThrow(SearchTermError);
    expect(() => prepareNquireTerm('  ')).toThrow(SearchTermError);
    expect(() => buildSearchNquirePlan({ db: 'pubmed', term: 'Ω' })).toThrow(SearchTermError);
  });

  it('builds the esummary plan for a search page and refuses empty or oversized pages', () => {
    expect(buildSearchSummaryPlan('PubMed', ['1', '2']).stages.map((s) => s.argv)).toEqual([['esummary', '-db', 'pubmed', '-id', '1,2']]);
    const hundred = Array.from({ length: 100 }, (_, i) => String(i + 1));
    expect(buildSearchSummaryPlan('pubmed', hundred).stages[0].argv[4]).toBe(hundred.join(','));
    expect(() => buildSearchSummaryPlan('pubmed', [])).toThrow();
    expect(() => buildSearchSummaryPlan('pubmed', [...hundred, '101'])).toThrow();
  });

  it('builds the esearch | efetch | epost plan used for large PubMed history sessions', () => {
    const payload = { db: 'PubMed', term: 'cancer', retstart: 10, retmax: 5, useHistory: true, sort: 'relevance' as const };
    const plan = buildSearchHistoryPlan(payload);
    expect(plan.stages.map((s) => s.argv)).toEqual([
      ['esearch', '-db', 'pubmed', '-query', 'cancer', '-sort', 'relevance'],
      ['efetch', '-db', 'pubmed', '-format', 'uid'],
      ['epost', '-db', 'pubmed'],
    ]);
  });

  it('builds esummary argv with ids or history', () => {
    const byIds = buildSummaryPlan({ db: 'pubmed', ids: ['1', '2'] });
    expect(byIds.stages[0].argv).toContain('-id');
    expect(byIds.stages[0].argv).toContain('1,2');

    const byHist = buildSummaryPlan({ db: 'pubmed', webEnv: 'W', queryKey: 1 });
    expect(byHist.stages.map((s) => s.argv)).toEqual([
      ['efetch', '-db', 'pubmed', '-format', 'uid', '-start', '1', '-stop', '20'],
      ['esummary', '-db', 'pubmed'],
    ]);
    expect(byHist.stages[0].stdin).toBe(buildHistoryMessage('pubmed', 'W', 1));
  });

  it('passes history sessions as an escaped ENTREZ_DIRECT message', () => {
    const message = buildHistoryMessage('PubMed', 'A<&>B', 3);
    expect(message).toContain('<Db>pubmed</Db>');
    expect(message).toContain('<WebEnv>A&lt;&amp;&gt;B</WebEnv>');
    expect(message).toContain('<QueryKey>3</QueryKey>');
  });

  it('builds efetch argv', () => {
    const plan = buildFetchPlan({ db: 'pubmed', ids: ['1'], format: 'xml' });
    expect(plan.stages[0].argv).toEqual(expect.arrayContaining(['efetch', '-db', 'pubmed', '-id', '1', '-format', 'xml']));
  });

  it('builds elink argv for target mode', () => {
    const plan = buildLinksPlan({ db: 'pubmed', ids: ['1'], mode: 'target', targetDb: 'pmc' });
    expect(plan.stages[0].argv).toContain('-target');
    expect(plan.stages[0].argv).toContain('pmc');
  });

  it('builds epost argv with stdin ids', () => {
    const plan = buildEpostPlan({ db: 'pubmed', ids: ['1', '2', '3'] });
    expect(plan.stages[0].argv).toEqual(['epost', '-db', 'pubmed']);
    expect(plan.stages[0].stdin).toBe('1\n2\n3\n');
  });

  it('builds einfo plan for discovery', () => {
    const plan = buildLinksPlan({ db: 'pubmed', mode: 'neighbors', ids: ['1'] });
    expect(plan.stages[0].tool).toBe('elink');
    expect(buildEinfoPlan('pubmed').stages[0].argv).toEqual(['einfo', '-db', 'pubmed']);
  });

  it('buildLinksPlan maps mode=available to einfo argv with no ids/history required', () => {
    const plan = buildLinksPlan({ db: 'PubMed', mode: 'available' });
    expect(plan.stages).toHaveLength(1);
    expect(plan.stages[0].tool).toBe('einfo');
    expect(plan.stages[0].argv).toEqual(['einfo', '-db', 'pubmed']);
  });

  it('buildLinksPlan keeps elink modes on elink and requires targetDb for target mode', () => {
    expect(buildLinksPlan({ db: 'pubmed', mode: 'neighbors', ids: ['1'] }).stages[0].tool).toBe('elink');
    expect(buildLinksPlan({ db: 'pubmed', mode: 'cited', ids: ['1'] }).stages[0].argv).toContain('-cited');
    expect(buildLinksPlan({ db: 'pubmed', mode: 'cites', ids: ['1'] }).stages[0].argv).toContain('-cites');
    expect(() => buildLinksPlan({ db: 'pubmed', mode: 'target', ids: ['1'] } as unknown as Parameters<typeof buildLinksPlan>[0])).toThrow(/targetDb/);
  });

  it('maps every FetchFormat literal to fixed -format argv', () => {
    // Exact FetchFormat literals from docs/contracts.md and src/shared/app.ts.
    const formats = [
      'abstract',
      'apa',
      'docsum',
      'fasta',
      'gb',
      'gbc',
      'medline',
      'native',
      'pubmed',
      'text',
      'xml',
    ] as const;
    for (const format of formats) {
      const plan = buildFetchPlan({ db: 'pubmed', ids: ['1'], format });
      expect(plan.stages[0].argv[0]).toBe('efetch');
      const formatIdx = plan.stages[0].argv.indexOf('-format');
      expect(formatIdx).toBeGreaterThan(-1);
      expect(plan.stages[0].argv[formatIdx + 1]).toBe(format);
    }
  });
});
