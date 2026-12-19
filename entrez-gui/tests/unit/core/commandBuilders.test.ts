import { describe, it, expect } from 'vitest';
import { buildSearchPlan, buildSummaryPlan, buildFetchPlan, buildLinksPlan, buildEpostPlan, buildEinfoPlan, buildHistoryMessage, buildSearchCountPlan, buildSearchHistoryPlan } from '../../../src/core/commands/builders';

describe('command builders', () => {
  it('builds the esearch | efetch UID page plan with filters', () => {
    const payload = { db: 'PubMed', term: 'cancer', retstart: 10, retmax: 5, useHistory: true, sort: 'relevance' as const };
    const plan = buildSearchPlan(payload);
    expect(plan.stages[0].argv[0]).toBe('esearch');
    expect(plan.stages[0].argv).toContain('-db');
    expect(plan.stages[0].argv).toContain('pubmed');
    expect(plan.stages[0].argv).toContain('-query');
    expect(plan.stages[0].argv).toContain('cancer');
    expect(plan.stages[0].argv).toContain('-sort');
    // EDirect 27.x esearch has no paging or history flags.
    for (const flag of ['-usehistory', '-retmax', '-retstart', '-WebEnv', '-query_key']) {
      expect(plan.stages[0].argv).not.toContain(flag);
    }
    expect(plan.stages[1].argv).toEqual(['efetch', '-db', 'pubmed', '-format', 'uid', '-start', '11', '-stop', '15']);

    expect(buildSearchCountPlan(payload).stages.map((s) => s.tool)).toEqual(['esearch']);
    expect(buildSearchHistoryPlan(payload).stages.map((s) => s.argv)).toEqual([
      plan.stages[0].argv,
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
