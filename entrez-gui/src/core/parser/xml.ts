/**
 * Safe XML parsing and Entrez mappers (architecture 7.6, contracts section 6).
 * Uses fast-xml-parser with entity/DTD processing disabled.
 */
import { XMLParser, XMLValidator } from 'fast-xml-parser';
import { LIMITS } from '../../shared/limits';
import type { ParserOutput, ParserSchema, ParserView, XmlNode, ParserTable, RawTextFormat } from '../../shared/parser';
import type { SafeValue } from '../../shared/errors';

export class XmlParseError extends Error {
  readonly code: 'INVALID_XML' | 'PARSER_LIMIT_EXCEEDED';
  constructor(code: 'INVALID_XML' | 'PARSER_LIMIT_EXCEEDED', message: string) {
    super(message);
    this.name = 'XmlParseError';
    this.code = code;
  }
}

const ENTITY_DECL_PATTERN = /<!\s*ENTITY\b/i;
const DOCTYPE_PATTERN = /<!\s*DOCTYPE\b/i;

export function parseXmlSafe(text: string, _maxRows: number = LIMITS.DEFAULT_MAX_ROWS): { root: XmlNode; warnings: string[] } {
  if (ENTITY_DECL_PATTERN.test(text)) {
    // Never process entity declarations (expansion/XXE vector).
    throw new XmlParseError('INVALID_XML', 'XML ENTITY declarations are not allowed');
  }
  // Strip DOCTYPE to avoid external DTD resolution while allowing normal NCBI XML.
  const sanitized = DOCTYPE_PATTERN.test(text) ? text.replace(/<!DOCTYPE[\s\S]*?>/i, '') : text;

  const validation = XMLValidator.validate(sanitized);
  if (validation !== true) {
    const msg = typeof validation === 'object' && validation && 'err' in validation
      ? String((validation as { err?: { msg?: string } }).err?.msg ?? 'Malformed XML')
      : 'Malformed XML';
    throw new XmlParseError('INVALID_XML', msg);
  }

  const parser = new XMLParser({
    ignoreAttributes: false,
    attributeNamePrefix: '@_',
    textNodeName: '#text',
    preserveOrder: false,
    trimValues: false,
    parseTagValue: false,
    parseAttributeValue: false,
    processEntities: false,
    htmlEntities: false,
    allowBooleanAttributes: true,
    // Do not resolve external entities; fast-xml-parser doesn't fetch, and we disabled entities above.
  });

  let parsed: unknown;
  try {
    parsed = parser.parse(sanitized);
  } catch (e) {
    throw new XmlParseError('INVALID_XML', `Malformed XML: ${e instanceof Error ? e.message : 'parse error'}`);
  }

  if (!parsed || typeof parsed !== 'object') {
    throw new XmlParseError('INVALID_XML', 'XML produced no document');
  }

  const warnings: string[] = [];
  const root = toXmlNodeRoot(parsed as Record<string, unknown>, warnings);
  enforceLimits(root, warnings);
  void _maxRows;
  return { root, warnings };
}

function toXmlNodeRoot(obj: Record<string, unknown>, warnings: string[]): XmlNode {
  // XMLParser returns an object with a single root key (or multiple). Pick the first non-?xml key.
  const keys = Object.keys(obj).filter((k) => k !== '?xml' && k !== '?pi');
  if (keys.length === 0) {
    throw new XmlParseError('INVALID_XML', 'XML has no root element');
  }
  const name = keys[0];
  return toNode(name, obj[name], 1, warnings);
}

function toNode(name: string, value: unknown, depth: number, warnings: string[]): XmlNode {
  if (depth > LIMITS.MAX_XML_DEPTH) {
    throw new XmlParseError('PARSER_LIMIT_EXCEEDED', 'XML depth limit exceeded');
  }
  const node: XmlNode = { name: String(name).slice(0, 256), attributes: {}, text: '', children: [] };
  if (value === null || value === undefined) return node;
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    node.text = String(value).slice(0, LIMITS.MAX_CELL_CHARS);
    return node;
  }
  if (Array.isArray(value)) {
    // Array at this level means repeated same-named children; represent as a wrapper
    for (const item of value) {
      if (typeof item === 'string' || typeof item === 'number' || typeof item === 'boolean') {
        node.children.push({ name: '#text', attributes: {}, text: String(item).slice(0, LIMITS.MAX_CELL_CHARS), children: [] });
      } else if (item && typeof item === 'object') {
        // merge object children
        for (const [k, v] of Object.entries(item as Record<string, unknown>)) {
          appendChild(node, k, v, depth + 1, warnings);
        }
      }
    }
    return node;
  }
  if (typeof value === 'object') {
    const rec = value as Record<string, unknown>;
    for (const [k, v] of Object.entries(rec)) {
      if (k === '#text') {
        node.text = String(v ?? '').slice(0, LIMITS.MAX_CELL_CHARS);
        continue;
      }
      if (k.startsWith('@_')) {
        node.attributes[k.slice(2)] = String(v ?? '').slice(0, LIMITS.MAX_CELL_CHARS);
        continue;
      }
      appendChild(node, k, v, depth + 1, warnings);
    }
    return node;
  }
  node.text = String(value).slice(0, LIMITS.MAX_CELL_CHARS);
  return node;
}

function appendChild(parent: XmlNode, name: string, value: unknown, depth: number, warnings: string[]): void {
  if (depth > LIMITS.MAX_XML_DEPTH) {
    throw new XmlParseError('PARSER_LIMIT_EXCEEDED', 'XML depth limit exceeded');
  }
  if (Array.isArray(value)) {
    for (const item of value) {
      parent.children.push(toNode(name, item, depth, warnings));
    }
    return;
  }
  parent.children.push(toNode(name, value, depth, warnings));
}

function countNodes(node: XmlNode): number {
  let n = 1;
  for (const c of node.children) n += countNodes(c);
  return n;
}

function enforceLimits(root: XmlNode, warnings: string[]): void {
  const total = countNodes(root);
  if (total > LIMITS.MAX_XML_NODES) {
    throw new XmlParseError('PARSER_LIMIT_EXCEEDED', `XML node limit exceeded (${total} > ${LIMITS.MAX_XML_NODES})`);
  }
  if (warnings.length > 32) warnings.length = 32;
}

export function detectSchema(text: string, hint?: ParserSchema): ParserSchema {
  if (hint) return hint;
  const t = text.trimStart();
  if (t.startsWith('>')) return 'fasta';
  if (/^LOCUS\s/m.test(t)) return 'genbank';
  if (!t.startsWith('<')) return 'text';
  if (/<eSearchResult[\s>]/.test(t)) return 'esearch';
  if (/<eSummaryResult[\s>]/.test(t) || /<DocumentSummarySet[\s>]/.test(t)) return 'esummary';
  if (/<PubmedArticleSet[\s>]/.test(t) || /<PubmedArticle[\s>]/.test(t)) return 'efetch-pubmed';
  if (/<eLinkResult[\s>]/.test(t)) return 'elink';
  if (/<ePostResult[\s>]/.test(t)) return 'epost';
  if (/<eInfoResult[\s>]/.test(t)) return 'einfo';
  if (/<GBSet[\s>]/.test(t) || /<INSDSet[\s>]/.test(t) || /<INSDSeq[\s>]/.test(t) || /<GBSeq[\s>]/.test(t)) return 'efetch-insdseq';
  if (/<TaxaSet[\s>]/.test(t)) return 'efetch-taxonomy';
  if (/<DocSum[\s>]/.test(t)) return 'efetch-docsum';
  return 'generic-xml';
}

function makeRawView(format: RawTextFormat, text: string): ParserView {
  return { kind: 'raw', format, preview: text.slice(0, LIMITS.MAX_PREVIEW_TEXT_CHARS) };
}

function textOf(node: XmlNode | undefined): string {
  if (!node) return '';
  if (node.text) return node.text;
  // collect direct text children
  const parts: string[] = [];
  for (const c of node.children) {
    if (c.name === '#text') parts.push(c.text);
  }
  if (parts.length > 0) return parts.join('');
  return node.text;
}

function child(node: XmlNode, name: string): XmlNode | undefined {
  return node.children.find((c) => c.name === name);
}
function children(node: XmlNode, name: string): XmlNode[] {
  return node.children.filter((c) => c.name === name);
}

function nodeToSafeValue(node: XmlNode, depth = 0): SafeValue {
  if (depth > LIMITS.MAX_XML_DEPTH) return node.text;
  if (node.children.length === 0) return node.text;
  // if only text-like children
  const hasElementChildren = node.children.some((c) => c.name !== '#text');
  if (!hasElementChildren) return textOf(node);
  const out: Record<string, SafeValue> = {};
  if (node.text.trim()) out._text = node.text.trim();
  for (const [k, v] of Object.entries(node.attributes)) out[`@${k}`] = v;
  for (const c of node.children) {
    if (c.name === '#text') continue;
    const val = nodeToSafeValue(c, depth + 1);
    if (Object.prototype.hasOwnProperty.call(out, c.name)) {
      const existing = out[c.name];
      if (Array.isArray(existing)) existing.push(val);
      else out[c.name] = [existing, val];
    } else {
      out[c.name] = val;
    }
  }
  return out;
}

function tableFromRows(rows: Array<Record<string, SafeValue>>, maxRows: number, warnings?: string[]): ParserTable {
  const columns: string[] = [];
  const seen = new Set<string>();
  let columnsTruncated = false;
  for (const row of rows) {
    for (const k of Object.keys(row)) {
      if (seen.has(k)) continue;
      if (columns.length >= LIMITS.MAX_COLUMNS) { columnsTruncated = true; continue; }
      seen.add(k);
      columns.push(k);
    }
  }
  if (columnsTruncated) warnings?.push(`Columns truncated to ${LIMITS.MAX_COLUMNS}`);
  const truncated = rows.length > maxRows;
  if (truncated) warnings?.push(`Rows truncated to ${maxRows}`);
  let cellTruncated = false;
  const limited = rows.slice(0, maxRows).map((r) => {
    const out: Record<string, SafeValue> = {};
    for (const col of columns) {
      const v = r[col];
      if (typeof v === 'string') {
        if (v.length > LIMITS.MAX_CELL_CHARS) {
          out[col] = v.slice(0, LIMITS.MAX_CELL_CHARS);
          cellTruncated = true;
        } else {
          out[col] = v;
        }
      } else out[col] = v === undefined ? null : v;
    }
    return out;
  });
  if (cellTruncated) warnings?.push(`Cell values truncated to ${LIMITS.MAX_CELL_CHARS} characters`);
  return { columns, rows: limited, truncated: truncated || columnsTruncated };
}

function parseEsearch(root: XmlNode, maxRows: number): { view: ParserView; recordCount: number; warnings: string[] } {
  const warnings: string[] = [];
  // detect Entrez error
  const errorList = child(root, 'ErrorList');
  if (errorList) {
    const phrases = children(errorList, 'PhraseNotFound').map(textOf).filter(Boolean);
    if (phrases.length > 0) warnings.push(`PhraseNotFound: ${phrases.join(', ')}`);
  }
  const idList = child(root, 'IdList');
  const ids = idList ? children(idList, 'Id').map(textOf) : [];
  const rows = ids.map((id) => ({ Id: id }));
  return { view: { kind: 'table', table: tableFromRows(rows, maxRows, warnings) }, recordCount: ids.length, warnings };
}

function parseEsummary(root: XmlNode, maxRows: number): { view: ParserView; recordCount: number; warnings: string[] } {
  const warnings: string[] = [];
  // Support DocumentSummarySet/DocumentSummary and also eSummaryResult/DocSum
  let summaries = children(root, 'DocumentSummary');
  if (summaries.length === 0) {
    const set = child(root, 'DocumentSummarySet');
    if (set) summaries = children(set, 'DocumentSummary');
  }
  if (summaries.length === 0) {
    summaries = children(root, 'DocSum'); // older format
  }
  const rows: Array<Record<string, SafeValue>> = summaries.map((ds) => {
    const uid = ds.attributes['uid'] ?? textOf(child(ds, 'Id')) ?? '';
    const row: Record<string, SafeValue> = { uid };
    // Old DocSum format: <Item Name="...">
    const items = children(ds, 'Item');
    if (items.length > 0) {
      for (const item of items) {
        const name = item.attributes['Name'] ?? item.attributes['name'] ?? 'Item';
        const val = item.children.length > 0 ? nodeToSafeValue(item) : (item.text || '');
        if (Object.prototype.hasOwnProperty.call(row, name)) {
          const existing = row[name];
          row[name] = Array.isArray(existing) ? [...existing, val as SafeValue] : [existing as SafeValue, val as SafeValue];
        } else {
          row[name] = val as SafeValue;
        }
      }
    } else {
      // Newer DocumentSummary format: direct child elements
      for (const c of ds.children) {
        if (c.name === '#text') continue;
        const val = c.children.length > 0 ? nodeToSafeValue(c) : c.text;
        if (Object.prototype.hasOwnProperty.call(row, c.name)) {
          const existing = row[c.name];
          row[c.name] = Array.isArray(existing) ? [...existing, val as SafeValue] : [existing as SafeValue, val as SafeValue];
        } else {
          row[c.name] = val as SafeValue;
        }
      }
    }
    return row;
  });
  return { view: { kind: 'table', table: tableFromRows(rows, maxRows, warnings) }, recordCount: rows.length, warnings };
}

function parseElink(root: XmlNode, maxRows: number): { view: ParserView; recordCount: number; warnings: string[] } {
  const warnings: string[] = [];
  const rows: Array<Record<string, SafeValue>> = [];
  const linkSets = children(root, 'LinkSet');
  for (const ls of linkSets) {
    const dbFrom = textOf(child(ls, 'DbFrom'));
    const idList = child(ls, 'IdList');
    const ids = idList ? children(idList, 'Id').map(textOf) : [];
    const linkSetDbs = children(ls, 'LinkSetDb');
    for (const ldb of linkSetDbs) {
      const dbTo = textOf(child(ldb, 'DbTo'));
      const linkName = textOf(child(ldb, 'LinkName'));
      const links = children(ldb, 'Link').map((l) => textOf(child(l, 'Id')) || textOf(l)).filter(Boolean);
      rows.push({ DbFrom: dbFrom, DbTo: dbTo, LinkName: linkName, SourceIds: ids.join(','), TargetIds: links.join(','), TargetCount: links.length });
    }
    // elinks style: <IdUrlList> / <LinkInfo> not common; also handle <Link> directly
    if (linkSetDbs.length === 0) {
      // maybe elinks output
      const infos = children(ls, 'LinkInfo');
      for (const info of infos) {
        rows.push({ DbFrom: dbFrom, DbTo: textOf(child(info, 'DbTo')), LinkName: textOf(child(info, 'LinkName')), Menu: textOf(child(info, 'Menu')), Priority: textOf(child(info, 'Priority')) });
      }
    }
  }
  return { view: { kind: 'table', table: tableFromRows(rows, maxRows, warnings) }, recordCount: rows.length, warnings };
}

function parseEpost(root: XmlNode): { view: ParserView; recordCount: number; warnings: string[] } {
  const warnings: string[] = [];
  const webEnv = textOf(child(root, 'WebEnv'));
  const queryKey = textOf(child(root, 'QueryKey'));
  const rows = [{ WebEnv: webEnv, QueryKey: queryKey }];
  return { view: { kind: 'table', table: tableFromRows(rows, LIMITS.DEFAULT_MAX_ROWS, warnings) }, recordCount: webEnv ? 1 : 0, warnings };
}

function parseEinfo(root: XmlNode, maxRows: number): { view: ParserView; recordCount: number; warnings: string[] } {
  const warnings: string[] = [];
  const rows: Array<Record<string, SafeValue>> = [];
  const dbInfo = child(root, 'DbInfo');
  const linkList = (dbInfo ? child(dbInfo, 'LinkList') : child(root, 'LinkList'));
  const links = linkList ? children(linkList, 'Link') : [];
  for (const link of links) {
    rows.push({
      Name: textOf(child(link, 'Name')),
      Menu: textOf(child(link, 'Menu')),
      Description: textOf(child(link, 'Description')),
      DbTo: textOf(child(link, 'DbTo')),
    });
  }
  return { view: { kind: 'table', table: tableFromRows(rows, maxRows, warnings) }, recordCount: rows.length, warnings };
}

function parseEfetchPubmed(root: XmlNode, maxRows: number): { view: ParserView; recordCount: number; warnings: string[] } {
  const warnings: string[] = [];
  const articles = root.name === 'PubmedArticleSet'
    ? children(root, 'PubmedArticle')
    : (root.name === 'PubmedArticle' ? [root] : children(root, 'PubmedArticle'));
  const rows: Array<Record<string, SafeValue>> = articles.map((art) => {
    const med = child(art, 'MedlineCitation') ?? art;
    const pmidNode = child(med, 'PMID');
    const article = child(med, 'Article');
    const title = textOf(child(article ?? med, 'ArticleTitle'));
    const abstractNode = child(article ?? med, 'Abstract');
    const abstractTexts = abstractNode ? children(abstractNode, 'AbstractText').map(textOf).filter(Boolean) : [];
    const abstract = abstractTexts.length > 0 ? abstractTexts.join(' ') : textOf(abstractNode);
    const authorList = child(article ?? med, 'AuthorList');
    const authors = authorList ? children(authorList, 'Author').map((a) => {
      const collective = textOf(child(a, 'CollectiveName'));
      if (collective) return collective;
      const last = textOf(child(a, 'LastName'));
      const fore = textOf(child(a, 'ForeName'));
      const initials = textOf(child(a, 'Initials'));
      const name = [last, fore || initials].filter(Boolean).join(' ').trim();
      return name || textOf(a);
    }).filter(Boolean) : [];
    const row: Record<string, SafeValue> = {
      pmid: textOf(pmidNode),
      title,
      authors,
      abstract,
    };
    // Preserve generic additional fields without overwriting flattened keys.
    const extra = nodeToSafeValue(art);
    if (extra && typeof extra === 'object' && !Array.isArray(extra)) {
      for (const [k, v] of Object.entries(extra as Record<string, SafeValue>)) {
        if (!(k in row)) row[k] = v;
      }
    }
    return row;
  });
  return { view: { kind: 'table', table: tableFromRows(rows, maxRows, warnings) }, recordCount: rows.length, warnings };
}

function parseGenericXml(root: XmlNode, maxRows: number): { view: ParserView; recordCount: number; warnings: string[] } {
  const warnings: string[] = [];
  // Try to infer a table from repeated children
  const names = root.children.map((c) => c.name).filter((n) => n !== '#text');
  const freq = new Map<string, number>();
  for (const n of names) freq.set(n, (freq.get(n) ?? 0) + 1);
  let recordName: string | undefined;
  let recordCount = 0;
  for (const [n, count] of freq.entries()) {
    if (count > 1 && count >= recordCount) { recordName = n; recordCount = count; }
  }
  if (recordName && recordCount > 1) {
    const records = children(root, recordName);
    const rows = records.map((r) => {
      const row: Record<string, SafeValue> = {};
      for (const c of r.children) {
        if (c.name === '#text') continue;
        const val = c.children.length > 0 ? nodeToSafeValue(c) : c.text;
        if (Object.prototype.hasOwnProperty.call(row, c.name)) {
          const existing = row[c.name];
          row[c.name] = Array.isArray(existing) ? [...existing, val as SafeValue] : [existing as SafeValue, val as SafeValue];
        } else {
          row[c.name] = val as SafeValue;
        }
      }
      return row;
    });
    return { view: { kind: 'table', table: tableFromRows(rows, maxRows, warnings) }, recordCount: rows.length, warnings };
  }
  return { view: { kind: 'tree', root }, recordCount: 1, warnings };
}

export function parseEntrezText(text: string, hint?: ParserSchema, maxRows: number = LIMITS.DEFAULT_MAX_ROWS): ParserOutput {
  const schema = detectSchema(text, hint);
  const warnings: string[] = [];

  // Raw/text formats
  if (schema === 'fasta') {
    const records = text.split(/^>/m).filter((s) => s.trim().length > 0);
    return { schema, view: makeRawView('fasta', text), recordCount: records.length, warnings };
  }
  if (schema === 'genbank') {
    const records = text.split(/^\/\/\s*$/m).filter((s) => s.trim().length > 0);
    return { schema, view: makeRawView('genbank', text), recordCount: Math.max(1, records.length), warnings };
  }
  if (schema === 'text') {
    return { schema, view: makeRawView('text', text), recordCount: text.trim() ? 1 : 0, warnings };
  }

  // XML
  const { root, warnings: xmlWarnings } = parseXmlSafe(text, maxRows);
  warnings.push(...xmlWarnings);

  // Upstream Entrez error detection (exit 0 cases are handled by caller; but we detect error docs)
  if (root.name === 'eSearchResult') {
    const err = child(root, 'ERROR');
    if (err && textOf(err)) {
      // signal via warning; caller maps to UPSTREAM_ERROR/RATE_LIMITED based on message
      warnings.push(`Entrez error: ${textOf(err).slice(0, 256)}`);
    }
  }

  let mapped: { view: ParserView; recordCount: number; warnings: string[] };
  switch (schema) {
    case 'esearch':
      mapped = parseEsearch(root, maxRows);
      break;
    case 'esummary':
      mapped = parseEsummary(root, maxRows);
      break;
    case 'elink':
    case 'elinks':
      mapped = parseElink(root, maxRows);
      break;
    case 'einfo':
      mapped = parseEinfo(root, maxRows);
      break;
    case 'epost':
      mapped = parseEpost(root);
      break;
    case 'efetch-pubmed':
      mapped = parseEfetchPubmed(root, maxRows);
      break;
    case 'efetch-docsum':
    case 'efetch-insdseq':
    case 'efetch-taxonomy':
    case 'generic-xml':
    default:
      mapped = parseGenericXml(root, maxRows);
      if (schema === 'generic-xml') {
        mapped.warnings.unshift('Unknown XML root; showing generic parsed view.');
      }
      break;
  }

  return {
    schema,
    view: mapped.view,
    recordCount: mapped.recordCount,
    warnings: [...warnings, ...mapped.warnings].slice(0, 32).map((w) => w.slice(0, 256)),
  };
}

export function detectUpstreamError(text: string): { code: 'UPSTREAM_ERROR' | 'RATE_LIMITED' | 'NETWORK_ERROR'; message: string } | null {
  const t = text.trim();
  if (/API rate limit exceeded|rate limit/i.test(t)) {
    return { code: 'RATE_LIMITED', message: 'NCBI rate limit exceeded' };
  }
  // Network/connectivity failures (from curl/Entrez tools). Keep patterns specific.
  if (/\b(ECONNREFUSED|ENOTFOUND|ECONNRESET|ETIMEDOUT|EHOSTUNREACH|ENETUNREACH)\b/i.test(t)
    || /could not resolve host|network is unreachable|unable to connect|connection refused|connection timed out|failed to connect|name or service not known|temporary failure in name resolution/i.test(t)) {
    return { code: 'NETWORK_ERROR', message: 'Network error while contacting NCBI' };
  }
  // Common Entrez error patterns
  if (/<ERROR>/i.test(t) && /Empty id list|Badly formed|Invalid|not found|error/i.test(t)) {
    const m = t.match(/<ERROR>([^<]{1,256})<\/ERROR>/i);
    return { code: 'UPSTREAM_ERROR', message: m ? m[1].trim() : 'Entrez reported an error' };
  }
  if (/Unable to obtain query|backend failed|Server Error/i.test(t) && t.startsWith('<')) {
    return { code: 'UPSTREAM_ERROR', message: 'Entrez reported an upstream error' };
  }
  return null;
}
