/**
 * Command builders and EDirect flag adapter (ADR-006).
 * Pure: returns argv arrays only. No shell strings.
 *
 * The Entrez Direct 27.x scripts accept only their own flags (for example,
 * esearch has no -retmax/-retstart/-usehistory options). Search therefore sends
 * one ESearch request directly with nquire (ADR-008) and asks esummary for the
 * page; other tools receive history sessions as an ENTREZ_DIRECT message on
 * stdin instead of -WebEnv/-query_key flags.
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

/**
 * The NCBI E-utilities base URL that Search sends ESearch requests to through
 * `nquire`. It is a constant: no payload field can change it (ADR-008).
 */
export const NQUIRE_EUTILS_URL = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/';
export const NQUIRE_ESEARCH_PAGE = 'esearch.fcgi';

/** PubMed serves only records 0..9998 of a result (a history session holds at most 9,999). */
export const PUBMED_MAX_RECORDS = 9_999;

/** Number of IDs per page for which Search also requests summaries. */
export const SEARCH_SUMMARY_MAX_IDS = 100;

export class SearchTermError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'SearchTermError';
  }
}

/**
 * Prepare a search term for `nquire -term`:
 * - accents are removed (nquire sends an empty term for non-ASCII input);
 *   characters that stay non-ASCII are rejected instead of being sent;
 * - nquire treats a value that starts with `-` as an option and strips ONE
 *   leading backslash, so a term starting with `-` or `\` gets one more `\`.
 */
export function prepareNquireTerm(term: string): string {
  const stripped = term.normalize('NFD').replace(/[\u0300-\u036f]/g, '').normalize('NFC').trim();
  if (stripped.length === 0) throw new SearchTermError('The search term is empty.');
  // eslint-disable-next-line no-control-regex
  if (/[^\x00-\x7f]/.test(stripped)) {
    throw new SearchTermError(
      'The search term contains characters that Search cannot send (only accents are converted); use plain ASCII letters.',
    );
  }
  return /^[-\\]/.test(stripped) ? `\\${stripped}` : stripped;
}

/**
 * ESearch sort values. `Journal`, `Title` and `Volume` are ignored by NCBI on
 * PubMed (it replies "Unknown sort schema ... ignored"); `Journal` maps to the
 * accepted `JournalName`. The other two are sent as they are so that NCBI's
 * own message reaches the user (old saved searches may carry them).
 */
export function mapNquireSort(db: string, sort: SearchPayload['sort']): string | undefined {
  if (!sort || sort === 'default') return undefined;
  if (sort === 'pub date') return 'pub_date';
  if (sort === 'Journal' && normDb(db) === 'pubmed') return 'JournalName';
  return sort;
}

/**
 * One direct ESearch request: count, ordered page of IDs, query translation,
 * warnings and (optionally) an NCBI history session. Neither the API key nor
 * the email is placed in argv.
 */
export function buildSearchNquirePlan(payload: SearchPayload, options: { useHistory?: boolean } = {}): CommandPlan {
  const db = normDb(payload.db);
  const argv = [
    'nquire', '-url', NQUIRE_EUTILS_URL, NQUIRE_ESEARCH_PAGE,
    '-db', db,
    '-term', prepareNquireTerm(payload.term),
    '-retstart', String(payload.retstart ?? 0),
    '-retmax', String(payload.retmax ?? 20),
  ];
  const sort = mapNquireSort(db, payload.sort);
  if (sort) pushIf(argv, '-sort', sort);
  if (payload.datetype) pushIf(argv, '-datetype', payload.datetype);
  if (payload.mindate) pushIf(argv, '-mindate', payload.mindate);
  if (payload.maxdate) pushIf(argv, '-maxdate', payload.maxdate);
  if (payload.webEnv && payload.queryKey !== undefined) {
    argv.push('-WebEnv', payload.webEnv, '-query_key', String(payload.queryKey));
  }
  if (options.useHistory) argv.push('-usehistory', 'y');
  return planOf([{ tool: 'nquire', argv }]);
}

/** Summaries for the IDs of the current search page (at most SEARCH_SUMMARY_MAX_IDS). */
export function buildSearchSummaryPlan(db: string, ids: string[]): CommandPlan {
  if (ids.length === 0 || ids.length > SEARCH_SUMMARY_MAX_IDS) {
    throw new Error(`Search summaries need 1..${SEARCH_SUMMARY_MAX_IDS} IDs`);
  }
  return planOf([{ tool: 'esummary', argv: ['esummary', '-db', normDb(db), '-id', ids.join(',')] }]);
}

/**
 * History session for a search whose NCBI session would be capped (PubMed,
 * more than 9,999 results): posts every matching UID and returns a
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
