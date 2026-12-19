/**
 * Command builders and EDirect flag adapter (ADR-006).
 * Pure: returns argv arrays only. No shell strings.
 *
 * The Entrez Direct 27.x scripts accept only their own flags (for example,
 * esearch has no -retmax/-retstart/-usehistory options). Paging is done with
 * EDirect pipeline semantics (esearch | efetch -format uid -start/-stop) and
 * history sessions are passed to downstream tools as an ENTREZ_DIRECT message
 * on stdin instead of -WebEnv/-query_key flags.
 */
import type { SearchPayload, SummaryPayload, FetchPayload, LinksPayload, EpostPayload } from '../../shared/domain';
import type { BinaryName } from '../../shared/app';
import { LIMITS } from '../../shared/limits';

export interface CommandStage {
  tool: BinaryName;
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

const xmlEscapeText = (value: string): string =>
  value.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

/**
 * Build the ENTREZ_DIRECT history message that EDirect tools read from stdin.
 * The Count value is only used by efetch/elink as a "results exist" gate
 * (elink prints an empty message when it is missing or zero), so a non-zero
 * placeholder is sufficient; actual paging is driven by -start/-stop.
 */
export function buildHistoryMessage(db: string, webEnv: string, queryKey: number): string {
  return [
    '<ENTREZ_DIRECT>',
    `  <Db>${xmlEscapeText(normDb(db))}</Db>`,
    `  <WebEnv>${xmlEscapeText(webEnv)}</WebEnv>`,
    `  <QueryKey>${xmlEscapeText(String(queryKey))}</QueryKey>`,
    '  <Count>1</Count>',
    '</ENTREZ_DIRECT>',
    '',
  ].join('\n');
}

const pageStart = (retstart: number | undefined): number => Math.max(1, (retstart ?? 0) + 1);
const pageStop = (retstart: number | undefined, retmax: number | undefined): number =>
  Math.max(1, (retstart ?? 0) + Math.max(1, retmax ?? 20));

function esearchArgv(payload: SearchPayload): string[] {
  const argv = ['esearch', '-db', normDb(payload.db), '-query', payload.term];
  if (payload.sort) pushIf(argv, '-sort', payload.sort);
  if (payload.datetype) pushIf(argv, '-datetype', payload.datetype);
  if (payload.mindate) pushIf(argv, '-mindate', payload.mindate);
  if (payload.maxdate) pushIf(argv, '-maxdate', payload.maxdate);
  return argv;
}

function esearchStage(payload: SearchPayload): CommandStage {
  const stage: CommandStage = { tool: 'esearch', argv: esearchArgv(payload) };
  if (payload.webEnv && payload.queryKey !== undefined) {
    stage.stdin = buildHistoryMessage(payload.db, payload.webEnv, payload.queryKey);
  }
  return stage;
}

function planOf(stages: CommandStage[]): CommandPlan {
  return { stages, display: stages.map((s) => s.argv.join(' ')).join(' | ') };
}

/** Count query: plain esearch output (ENTREZ_DIRECT or eSearchResult XML). */
export function buildSearchCountPlan(payload: SearchPayload): CommandPlan {
  return planOf([esearchStage(payload)]);
}

/**
 * Page of matching UIDs: esearch piped into efetch -format uid. The esearch
 * stage produces a history/query message that efetch consumes on stdin.
 */
export function buildSearchPlan(payload: SearchPayload): CommandPlan {
  const efetchArgv = [
    'efetch',
    '-db',
    normDb(payload.db),
    '-format',
    'uid',
    '-start',
    String(pageStart(payload.retstart)),
    '-stop',
    String(pageStop(payload.retstart, payload.retmax)),
  ];
  return planOf([esearchStage(payload), { tool: 'efetch', argv: efetchArgv }]);
}

/**
 * History session for a search: posts every matching UID and returns a
 * WebEnv/QueryKey message. epost ignores the date filters in the esearch
 * message, so efetch, which applies them, expands the query into UIDs first.
 */
export function buildSearchHistoryPlan(payload: SearchPayload): CommandPlan {
  const db = normDb(payload.db);
  return planOf([
    esearchStage(payload),
    { tool: 'efetch', argv: ['efetch', '-db', db, '-format', 'uid'] },
    { tool: 'epost', argv: ['epost', '-db', db] },
  ]);
}

export function buildSummaryPlan(payload: SummaryPayload): CommandPlan {
  const db = normDb(payload.db);
  if (payload.ids && payload.ids.length > 0) {
    const start = payload.retstart ?? 0;
    const end = start + (payload.retmax ?? 20);
    const page = payload.ids.slice(start, end);
    if (page.length === 0) {
      return planOf([{ tool: 'esummary', argv: ['esummary', '-db', db], stdin: '' }]);
    }
    return planOf([{ tool: 'esummary', argv: ['esummary', '-db', db, '-id', page.join(',')] }]);
  }
  const stdin = payload.webEnv && payload.queryKey !== undefined
    ? buildHistoryMessage(db, payload.webEnv, payload.queryKey)
    : undefined;
  // History sessions cannot be paged directly by esummary; first select the
  // requested UID page with efetch, then pipe those UIDs into esummary.
  const uidStage: CommandStage = {
    tool: 'efetch',
    argv: [
      'efetch',
      '-db',
      db,
      '-format',
      'uid',
      '-start',
      String(pageStart(payload.retstart)),
      '-stop',
      String(pageStop(payload.retstart, payload.retmax)),
    ],
    ...(stdin ? { stdin } : {}),
  };
  return planOf([uidStage, { tool: 'esummary', argv: ['esummary', '-db', db] }]);
}

export function buildFetchPlan(payload: FetchPayload): CommandPlan {
  const db = normDb(payload.db);
  const argv = ['efetch', '-db', db];
  if (payload.ids && payload.ids.length > 0) {
    argv.push('-id', payload.ids.join(','));
  }
  pushIf(argv, '-format', payload.format);
  pushIf(argv, '-start', pageStart(payload.retstart));
  pushIf(argv, '-stop', pageStop(payload.retstart, payload.retmax));
  const stage: CommandStage = { tool: 'efetch', argv };
  if ((!payload.ids || payload.ids.length === 0) && payload.webEnv && payload.queryKey !== undefined) {
    stage.stdin = buildHistoryMessage(db, payload.webEnv, payload.queryKey);
  }
  return planOf([stage]);
}

export function buildLinksPlan(payload: LinksPayload): CommandPlan {
  if (payload.mode === 'available') {
    // Current Entrez Direct releases ship einfo (not the legacy elinks script)
    // to enumerate the link targets available for a database.
    const argv = ['einfo', '-db', normDb(payload.db)];
    return planOf([{ tool: 'einfo', argv }]);
  }

  if (payload.mode === 'target' && payload.targetDb === undefined) {
    throw new Error('targetDb required for target mode');
  }

  const tool = 'elink';
  const argv = [tool, '-db', normDb(payload.db)];
  const useHistory = (!payload.ids || payload.ids.length === 0) && Boolean(payload.webEnv) && payload.queryKey !== undefined;
  if (payload.ids && payload.ids.length > 0) {
    argv.push('-id', payload.ids.join(','));
  }
  if (payload.mode === 'target' && payload.targetDb) {
    argv.push('-target', normDb(payload.targetDb));
  }
  if (payload.mode === 'neighbors') argv.push('-related');
  if (payload.mode === 'cited') argv.push('-cited');
  if (payload.mode === 'cites') argv.push('-cites');
  const stage: CommandStage = { tool, argv };
  if (useHistory) stage.stdin = buildHistoryMessage(payload.db, payload.webEnv as string, payload.queryKey as number);
  return planOf([stage]);
}

export function buildEinfoPlan(db: string): CommandPlan {
  const argv = ['einfo', '-db', normDb(db)];
  return planOf([{ tool: 'einfo', argv }]);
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
