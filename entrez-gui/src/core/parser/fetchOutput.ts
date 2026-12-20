/**
 * Checks on efetch output that decide whether a successful run returned any
 * record at all, and which requested PubMed IDs are absent from an XML result.
 * Both checks are deliberately conservative: output with real content is never
 * flagged.
 */

/** Warning shown when NCBI answered a fetch without any record. */
export const NO_RECORDS_WARNING = 'NCBI returned no records for this request. Check the IDs and the database.';

const XML_DECLARATION = /<\?xml[\s\S]*?\?>/gi;
const XML_COMMENT = /<!--[\s\S]*?-->/g;
const DOCTYPE = /<!DOCTYPE[^>[]*(\[[\s\S]*?\])?\s*>/gi;
const EMPTY_PUBMED_SET = /^<PubmedArticleSet(\s[^>]*)?\s*\/>$|^<PubmedArticleSet(\s[^>]*)?>\s*<\/PubmedArticleSet>$/;
const NUMBERING_ONLY = /^\s*\d+\.\s*$/;

/**
 * True when the stdout of a successful efetch holds no record: empty or
 * whitespace-only text, only list numbering such as "1. ", or an XML document
 * with a declaration and DOCTYPE but no root element (or an empty
 * PubmedArticleSet).
 */
export function isRecordlessFetchOutput(stdout: string): boolean {
  const text = stdout.trim();
  if (text === '') return true;
  if (text.startsWith('<')) {
    const rest = text.replace(XML_DECLARATION, '').replace(XML_COMMENT, '').replace(DOCTYPE, '').trim();
    return rest === '' || EMPTY_PUBMED_SET.test(rest);
  }
  return text.split(/\r?\n/).every((line) => line.trim() === '' || NUMBERING_ONLY.test(line));
}

/**
 * Requested IDs that do not appear in a PubMed XML result. `found` is the set
 * of PMIDs of the parsed records; an ID also counts as present when the raw
 * output holds it as an element value, which covers record types the parser
 * does not list.
 */
export function missingRequestedIds(requested: readonly string[], found: ReadonlySet<string>, rawXml: string): string[] {
  const missing: string[] = [];
  for (const id of new Set(requested)) {
    if (found.has(id)) continue;
    if (rawXml.includes(`>${id}<`)) continue;
    missing.push(id);
  }
  return missing;
}

/** Warning that names up to 10 missing IDs. */
export function missingIdsWarning(missing: readonly string[]): string {
  const shown = missing.slice(0, 10).join(', ');
  const more = missing.length > 10 ? ` and ${missing.length - 10} more` : '';
  return `NCBI returned no record for ${missing.length} requested ID${missing.length === 1 ? '' : 's'}: ${shown}${more}.`;
}
