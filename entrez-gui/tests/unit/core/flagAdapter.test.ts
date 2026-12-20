import { describe, it, expect } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { buildSearchNquirePlan, buildSearchSummaryPlan, buildSearchHistoryPlan, buildSummaryPlan, buildFetchPlan, buildLinksPlan, buildEpostPlan } from '../../../src/core/commands/builders';
import { FREE_COMMAND_OPTION_ALLOWLIST, parseFreeCommand } from '../../../src/core/freeCommand/parser';

const readHelp = (tool: string): string =>
  fs.readFileSync(path.resolve(__dirname, '../../fixtures/core/help', `${tool}.help.txt`), 'utf8');

const extractFlags = (argv: string[]): string[] => argv.filter((t) => t.startsWith('-'));

// Accepted by the xtract 27.0 binary but missing from its -help text.
const UNDOCUMENTED_OPTIONS: Record<string, readonly string[]> = { xtract: ['-record'] };

describe('PLAT-06 / ADR-006 flag adapter', () => {
  it('every flag emitted by builders appears in the corresponding help fixture', () => {
    const cases: Array<{ tool: string; argv: string[] }> = [
      { tool: 'esearch', argv: buildSearchHistoryPlan({ db: 'pubmed', term: 'cancer', useHistory: true, retmax: 1, retstart: 0, sort: 'relevance', datetype: 'pdat', mindate: '2020', maxdate: '2021', webEnv: 'W', queryKey: 1 }).stages[0].argv },
      { tool: 'esummary', argv: buildSearchSummaryPlan('pubmed', ['1', '2']).stages[0].argv },
      { tool: 'esummary', argv: buildSummaryPlan({ db: 'pubmed', ids: ['1'], retmax: 1, retstart: 0, webEnv: 'W', queryKey: 1 }).stages[0].argv },
      { tool: 'efetch', argv: buildFetchPlan({ db: 'pubmed', ids: ['1'], format: 'xml', retmax: 1, retstart: 0, webEnv: 'W', queryKey: 1 }).stages[0].argv },
      { tool: 'elink', argv: buildLinksPlan({ db: 'pubmed', mode: 'target', ids: ['1'], targetDb: 'gene', webEnv: 'W', queryKey: 1 }).stages[0].argv },
      { tool: 'elink', argv: buildLinksPlan({ db: 'pubmed', mode: 'cited', ids: ['1'] }).stages[0].argv },
      { tool: 'elink', argv: buildLinksPlan({ db: 'pubmed', mode: 'cites', ids: ['1'] }).stages[0].argv },
      { tool: 'einfo', argv: buildLinksPlan({ db: 'pubmed', mode: 'available' }).stages[0].argv },
      { tool: 'epost', argv: buildEpostPlan({ db: 'pubmed', ids: ['1'] }).stages[0].argv },
    ];

    for (const c of cases) {
      const help = readHelp(c.tool);
      for (const flag of extractFlags(c.argv)) {
        expect(help, `${c.tool} help missing ${flag}`).toContain(flag);
      }
    }
  });

  it('nquire: -url is documented; the ESearch parameters are exactly the expected set', () => {
    const plan = buildSearchNquirePlan({ db: 'pubmed', term: 'cancer', retmax: 1, retstart: 0, sort: 'relevance', datetype: 'pdat', mindate: '2020', maxdate: '2021', webEnv: 'W', queryKey: 1 }, { useHistory: true });
    const argv = plan.stages[0].argv;
    const flags = extractFlags(argv);
    expect(readHelp('nquire')).toContain('-url');
    // nquire forwards every other -name value pair to ESearch as a parameter.
    expect(flags).toEqual(['-url', '-db', '-term', '-retstart', '-retmax', '-sort', '-datetype', '-mindate', '-maxdate', '-WebEnv', '-query_key', '-usehistory']);
  });

  it('every Free Command allowlisted option appears in the corresponding tool help fixture', () => {
    for (const [tool, options] of Object.entries(FREE_COMMAND_OPTION_ALLOWLIST)) {
      const help = readHelp(tool);
      for (const opt of options) {
        if (UNDOCUMENTED_OPTIONS[tool]?.includes(opt)) continue;
        expect(help, `${tool} help missing allowlisted option ${opt}`).toContain(opt);
      }
    }
  });

  it('unknown/forbidden options fail closed', () => {
    expect(() => parseFreeCommand('esearch -db pubmed -query cancer -banana nope')).toThrow();
    expect(() => parseFreeCommand('xtract -input foo.xml')).toThrow();
    expect(() => parseFreeCommand('efetch -db pubmed -id 1 -exec nope')).toThrow();
  });
});
