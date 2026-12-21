/**
 * Search result parsing (ADR-008): the ESearch reply produced by `nquire` and
 * the esummary documents of one page, reduced to the fields the Search view
 * shows. Pure: no Node/Electron imports. Text is never interpreted as markup.
 */
import { parseXmlSafe } from './xml';
import { LIMITS } from '../../shared/limits';
import type { SearchRecord } from '../../shared/domain';
import type { XmlNode } from '../../shared/parser';

export interface ParsedESearch {
  count: number;
  /** RetStart reported by NCBI, when present. */
  retstart?: number;
  /** RetMax reported by NCBI (number of IDs returned), when present. */
  retmax?: number;
  ids: string[];
  queryTranslation?: string;
  webEnv?: string;
  queryKey?: number;
  /** NCBI ErrorList/WarningList messages, one line each. */
  warnings: string[];
  /** Text of an <ERROR> element (for example "Invalid db name specified: x"), when NCBI sent one. */
  upstreamError?: string;
}

const child = (node: XmlNode, name: string): XmlNode | undefined => node.children.find((c) => c.name === name);
const childrenNamed = (node: XmlNode, name: string): XmlNode[] => node.children.filter((c) => c.name === name);

/** Text of a node, including the text of nested elements when it has no text of its own. */
function nodeText(node: XmlNode | undefined): string {
  if (!node) return '';
  const own = node.text.trim();
  if (own) return own;
  return node.children.map((c) => nodeText(c)).filter(Boolean).join(' ').trim();
}

const NAMED_ENTITIES: Record<string, string> = { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" };

/** The XML parser keeps entities as written; decode them for display as text. */
export function decodeXmlEntities(text: string): string {
  return text.replace(/&(?:#x([0-9a-fA-F]{1,6})|#(\d{1,7})|([a-zA-Z]+));/g, (whole, hex: string | undefined, dec: string | undefined, name: string | undefined) => {
    if (name !== undefined) return NAMED_ENTITIES[name] ?? whole;
    const code = hex !== undefined ? parseInt(hex, 16) : parseInt(dec as string, 10);
    if (!Number.isFinite(code) || code < 0x20 || code > 0x10ffff || (code >= 0xd800 && code <= 0xdfff)) return whole;
    return String.fromCodePoint(code);
  });
}

const clean = (text: string): string => decodeXmlEntities(text).replace(/\s+/g, ' ').trim();

function messageOf(name: string, text: string): string {
  const body = clean(text);
  if (name === 'OutputMessage') return `NCBI: ${body}`;
  return `NCBI ${name}: ${body}`;
}

/**
 * Parse the eSearchResult XML of one ESearch request. Throws XmlParseError when
 * the text is not valid XML or the root is not eSearchResult. An <ERROR>
 * element is not handled here: callers detect upstream errors first.
 */
export function parseESearchResult(xml: string): ParsedESearch {
  const { root } = parseXmlSafe(xml);
  const errorNode = root.name === 'ERROR' ? root : child(root, 'ERROR');
  if (errorNode) {
    const message = clean(nodeText(errorNode)) || 'Entrez reported an error';
    return { count: 0, ids: [], warnings: [], upstreamError: message.slice(0, 256) };
  }
  if (root.name !== 'eSearchResult') {
    throw Object.assign(new Error(`Expected eSearchResult, got ${root.name}`), { name: 'XmlParseError', code: 'INVALID_XML' });
  }
  const num = (name: string): number | undefined => {
    const t = child(root, name)?.text.trim();
    if (!t || !/^\d+$/.test(t)) return undefined;
    return Number(t);
  };
  const idList = child(root, 'IdList');
  const ids = idList
    ? childrenNamed(idList, 'Id').map((n) => n.text.trim()).filter(Boolean)
    : [];
  const warnings: string[] = [];
  for (const listName of ['ErrorList', 'WarningList']) {
    const list = child(root, listName);
    if (!list) continue;
    for (const item of list.children) {
      const text = nodeText(item);
      if (!text) continue;
      const line = messageOf(item.name, text);
      if (!warnings.includes(line)) warnings.push(line);
    }
  }
  const webEnv = child(root, 'WebEnv')?.text.trim();
  const queryKey = num('QueryKey');
  const queryTranslation = clean(child(root, 'QueryTranslation')?.text ?? '');
  return {
    count: num('Count') ?? 0,
    ...(num('RetStart') !== undefined ? { retstart: num('RetStart') } : {}),
    ...(num('RetMax') !== undefined ? { retmax: num('RetMax') } : {}),
    ids: Array.from(new Set(ids)).slice(0, LIMITS.MAX_IDS),
    ...(queryTranslation ? { queryTranslation } : {}),
    ...(webEnv ? { webEnv } : {}),
    ...(queryKey !== undefined && queryKey > 0 ? { queryKey } : {}),
    warnings: warnings.map((w) => w.slice(0, 256)),
  };
}

const YEAR = /(?:^|\D)(\d{4})(?!\d)/;

function yearOf(doc: XmlNode): string | undefined {
  for (const field of ['PubDate', 'SortPubDate', 'EPubDate']) {
    const m = YEAR.exec(nodeText(child(doc, field)));
    if (m) return m[1];
  }
  return undefined;
}

/**
 * Where the display title lives, for databases whose DocumentSummary has none of
 * the generic fields. Each entry is an ordered list of candidate paths below
 * DocumentSummary (first non-empty value wins). Databases not listed keep the
 * generic fields only.
 */
type TitleRule =
  | { paths: string[] }
  /** Several values joined with " · " (those that exist, without repeats). */
  | { join: string[] }
  /** The path depends on the value of d_object_type; other types get no title here. */
  | { byObjectType: Record<string, string[]> };

const TITLE_RULES: Record<string, TitleRule> = {
  sra: { paths: ['ExpXml/Summary/Title'] },
  // Lower case on purpose: the nested Samples/Sample/Title is a sample title, not the series title.
  gds: { paths: ['title'] },
  clinvar: { paths: ['title'] },
  taxonomy: { paths: ['ScientificName'] },
  assembly: { join: ['AssemblyName', 'Organism'] },
  pccompound: { paths: ['SynonymList/string', 'IUPACName', 'MolecularFormula'] },
  mesh: { paths: ['DS_MeshTerms/string'] },
  bioproject: { paths: ['Project_Title'] },
  structure: { paths: ['PdbDescr'] },
  gtr: { paths: ['TestName'] },
  pcassay: { paths: ['AssayName'] },
  pcsubstance: { paths: ['SynonymList/string'] },
  geoprofiles: { paths: ['title'] },
  // The title of the paper that reported the association.
  grasp: { paths: ['publication/title'] },
  protfam: { paths: ['DispProductName/string'] },
  proteinclusters: { paths: ['Definition'] },
  // Institution and collection: one institution can have several collections.
  biocollections: { join: ['iname', 'cname'] },
  nlmcatalog: { paths: ['TitleMainList/TitleMain/Title'] },
  orgtrack: { paths: ['TITLE'] },
  // The annotation name alone (for example RS_2023_10) does not say which organism it is.
  annotinfo: { join: ['AnnotName', 'Organism'] },
  // Never the parent's name (d_*_parent/.../d_parent_name): that is the study, not the record.
  gap: {
    byObjectType: {
      study: ['d_study_results/d_study_name'],
      dataset: ['d_dataset_results/d_dataset_name'],
      variable: ['d_variable_results/d_variable_name'],
      document: ['d_document_results/d_document_name'],
      analysis: ['d_analysis_results/d_analysis_name'],
    },
  },
};

const GENERIC_TITLE_FIELDS = ['Title', 'Description', 'Name', 'Caption'];
const TITLE_JOINER = ' \u00b7 ';

/** Cleaned texts of every node reached by a slash-separated path below `doc`, in document order. */
function textsAt(doc: XmlNode, path: string): string[] {
  let nodes: XmlNode[] = [doc];
  for (const segment of path.split('/')) nodes = nodes.flatMap((n) => childrenNamed(n, segment));
  return nodes.map((n) => clean(nodeText(n))).filter(Boolean);
}

function firstAt(doc: XmlNode, paths: string[]): string | undefined {
  for (const path of paths) {
    const [first] = textsAt(doc, path);
    if (first) return first;
  }
  return undefined;
}

function titleOf(doc: XmlNode, db: string): string | undefined {
  const rule = Object.hasOwn(TITLE_RULES, db) ? TITLE_RULES[db] : undefined;
  let found: string | undefined;
  if (rule && 'paths' in rule) {
    found = firstAt(doc, rule.paths);
  } else if (rule && 'join' in rule) {
    const parts = rule.join.map((path) => firstAt(doc, [path])).filter((v): v is string => Boolean(v));
    found = parts.length > 0 ? Array.from(new Set(parts)).join(TITLE_JOINER) : undefined;
  } else if (rule) {
    const type = clean(nodeText(child(doc, 'd_object_type')));
    const paths = Object.hasOwn(rule.byObjectType, type) ? rule.byObjectType[type] : undefined;
    found = paths ? firstAt(doc, paths) : undefined;
  }
  if (!found) found = firstAt(doc, GENERIC_TITLE_FIELDS);
  return found ? found.slice(0, 1024) : undefined;
}

function authorsOf(doc: XmlNode): string[] {
  const out: string[] = [];
  const authors = child(doc, 'Authors');
  if (authors) {
    for (const a of childrenNamed(authors, 'Author')) {
      const name = clean(nodeText(child(a, 'Name')) || (a.children.length === 0 ? a.text : ''));
      if (name) out.push(name.slice(0, 128));
    }
  }
  const authorList = child(doc, 'AuthorList');
  if (out.length === 0 && authorList) {
    for (const a of childrenNamed(authorList, 'Author')) {
      const name = clean(nodeText(child(a, 'Name')) || nodeText(a));
      if (name) out.push(name.slice(0, 128));
    }
  }
  return out;
}

/** Title, authors, and year of one DocumentSummary. Missing fields are omitted, never invented. */
export function extractSearchRecordFields(doc: XmlNode, db: string): Omit<SearchRecord, 'uid'> {
  const title = titleOf(doc, db);
  const authors = authorsOf(doc);
  const year = yearOf(doc);
  return {
    ...(title ? { title } : {}),
    ...(authors.length > 0 ? { authors } : {}),
    ...(year ? { year } : {}),
  };
}

export type SearchRecordsOutcome =
  | { ok: true; records: SearchRecord[] }
  | { ok: false; reason: string };

/**
 * Records for one page, in the order of `ids`. Fails (so the caller keeps the
 * IDs and adds a warning) when the XML is invalid or the summaries do not
 * cover exactly the IDs of the page.
 */
export function extractSearchRecords(xml: string, ids: string[], db: string): SearchRecordsOutcome {
  let root: XmlNode;
  try {
    root = parseXmlSafe(xml).root;
  } catch (e) {
    return { ok: false, reason: e instanceof Error ? e.message : 'invalid XML' };
  }
  const set = root.name === 'DocumentSummarySet' ? root : child(root, 'DocumentSummarySet');
  if (!set) return { ok: false, reason: 'no DocumentSummarySet in the output' };
  const byUid = new Map<string, XmlNode>();
  for (const doc of childrenNamed(set, 'DocumentSummary')) {
    const uid = nodeText(child(doc, 'Id')) || doc.attributes['uid'] || '';
    if (uid) byUid.set(uid, doc);
  }
  const missing = ids.filter((id) => !byUid.has(id));
  if (missing.length > 0 || byUid.size !== ids.length) {
    return { ok: false, reason: `summaries cover ${byUid.size} of ${ids.length} IDs` };
  }
  return { ok: true, records: ids.map((uid) => ({ uid, ...extractSearchRecordFields(byUid.get(uid) as XmlNode, db) })) };
}
