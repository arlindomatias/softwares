/**
 * Command builders and EDirect flag adapter (ADR-006).
 * Pure: returns argv arrays only. No shell strings.
 */
import type { SearchPayload, SummaryPayload, FetchPayload, LinksPayload, EpostPayload } from '../../shared/domain';
import { LIMITS } from '../../shared/limits';

export interface CommandStage {
  tool: 'esearch' | 'esummary' | 'efetch' | 'elink' | 'elinks' | 'epost' | 'xtract';
  argv: string[];
  stdin?: string;
}

export interface CommandPlan {
  stages: CommandStage[];
  display: string;
}

const normDb = (db: string): string => db.trim().toLowerCase();

const pushIf = (argv: string[], flag: string, value: string | number | undefined): void => {
  if (value === undefined) return;
  argv.push(flag, String(value));
};

export function buildSearchPlan(payload: SearchPayload): CommandPlan {
  const argv = ['esearch', '-db', normDb(payload.db), '-query', payload.term];
  pushIf(argv, '-retmax', payload.retmax ?? 20);
  pushIf(argv, '-retstart', payload.retstart ?? 0);
  if (payload.sort) pushIf(argv, '-sort', payload.sort);
  if (payload.datetype) pushIf(argv, '-datetype', payload.datetype);
  if (payload.mindate) pushIf(argv, '-mindate', payload.mindate);
  if (payload.maxdate) pushIf(argv, '-maxdate', payload.maxdate);
  if (payload.useHistory) argv.push('-usehistory');
  if (payload.webEnv) pushIf(argv, '-WebEnv', payload.webEnv);
  if (payload.queryKey !== undefined) pushIf(argv, '-query_key', payload.queryKey);
  return { stages: [{ tool: 'esearch', argv }], display: argv.join(' ') };
}

export function buildSummaryPlan(payload: SummaryPayload): CommandPlan {
  const argv = ['esummary', '-db', normDb(payload.db)];
  if (payload.ids && payload.ids.length > 0) {
    argv.push('-id', payload.ids.join(','));
  }
  if (payload.webEnv) pushIf(argv, '-WebEnv', payload.webEnv);
  if (payload.queryKey !== undefined) pushIf(argv, '-query_key', payload.queryKey);
  pushIf(argv, '-retmax', payload.retmax ?? 20);
  pushIf(argv, '-retstart', payload.retstart ?? 0);
  return { stages: [{ tool: 'esummary', argv }], display: argv.join(' ') };
}

export function buildFetchPlan(payload: FetchPayload): CommandPlan {
  const argv = ['efetch', '-db', normDb(payload.db)];
  if (payload.ids && payload.ids.length > 0) {
    argv.push('-id', payload.ids.join(','));
  }
  if (payload.webEnv) pushIf(argv, '-WebEnv', payload.webEnv);
  if (payload.queryKey !== undefined) pushIf(argv, '-query_key', payload.queryKey);
  pushIf(argv, '-format', payload.format);
  pushIf(argv, '-retmax', payload.retmax ?? 20);
  pushIf(argv, '-retstart', payload.retstart ?? 0);
  return { stages: [{ tool: 'efetch', argv }], display: argv.join(' ') };
}

export function buildLinksPlan(payload: LinksPayload): CommandPlan {
  if (payload.mode === 'available') {
    // Available-link discovery uses elinks (no ids/WebEnv/query_key required; ignored if supplied).
    const argv = ['elinks', '-db', normDb(payload.db)];
    return { stages: [{ tool: 'elinks', argv }], display: argv.join(' ') };
  }

  if (payload.mode === 'target' && payload.targetDb === undefined) {
    throw new Error('targetDb required for target mode');
  }

  const tool = 'elink';
  const argv = [tool, '-db', normDb(payload.db)];
  if (payload.ids && payload.ids.length > 0) {
    argv.push('-id', payload.ids.join(','));
  }
  if (payload.webEnv) pushIf(argv, '-WebEnv', payload.webEnv);
  if (payload.queryKey !== undefined) pushIf(argv, '-query_key', payload.queryKey);
  if (payload.mode === 'target' && payload.targetDb) {
    argv.push('-target', normDb(payload.targetDb));
  }
  if (payload.mode === 'cited') argv.push('-cited');
  if (payload.mode === 'cites') argv.push('-cites');
  // neighbors is default elink behavior
  return { stages: [{ tool, argv }], display: argv.join(' ') };
}

export function buildElinksPlan(db: string): CommandPlan {
  const argv = ['elinks', '-db', normDb(db)];
  return { stages: [{ tool: 'elinks', argv }], display: argv.join(' ') };
}

export function buildEpostPlan(payload: EpostPayload): CommandPlan {
  const argv = ['epost', '-db', normDb(payload.db)];
  const stdin = payload.ids.join('\n') + '\n';
  return { stages: [{ tool: 'epost', argv, stdin }], display: argv.join(' ') };
}

export function normalizeIds(ids: string[] | undefined): string[] {
  if (!ids) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  for (const id of ids) {
    const v = id.trim();
    if (!v) continue;
    if (seen.has(v)) continue;
    seen.add(v);
    out.push(v);
    if (out.length > LIMITS.MAX_IDS) break;
  }
  return out;
}
