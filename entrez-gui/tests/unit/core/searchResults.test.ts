import { describe, it, expect } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import {
  decodeXmlEntities,
  extractSearchRecordFields,
  extractSearchRecords,
  parseESearchResult,
} from '../../../src/core/parser/searchResults';
import { parseXmlSafe } from '../../../src/core/parser/xml';

const fixture = (name: string): string => fs.readFileSync(path.resolve(__dirname, '../../fixtures/core', name), 'utf8');
const fieldsOf = (xml: string) => extractSearchRecordFields(parseXmlSafe(xml).root.children[0]);

describe('parseESearchResult', () => {
  it('reads count, paging, ordered IDs, translation, and the session', () => {
    const parsed = parseESearchResult(fixture('esearch.nquire.xml'));
    expect(parsed).toMatchObject({
      count: 2,
      retstart: 0,
      retmax: 2,
      ids: ['12345', '67890'],
      webEnv: 'MCID_abc123',
      queryKey: 1,
      warnings: [],
    });
    expect(parsed.queryTranslation).toBe('"neoplasms"[MeSH Terms] OR "neoplasms"[All Fields] OR "cancer"[All Fields]');
  });

  it('has no session when NCBI sent none', () => {
    const parsed = parseESearchResult(fixture('esearch.nquire.nohistory.xml'));
    expect(parsed.webEnv).toBeUndefined();
    expect(parsed.queryKey).toBeUndefined();
  });

  it('turns ErrorList and WarningList into warnings and keeps an empty result a success', () => {
    const parsed = parseESearchResult(fixture('esearch.nquire.empty.xml'));
    expect(parsed.count).toBe(0);
    expect(parsed.ids).toEqual([]);
    expect(parsed.upstreamError).toBeUndefined();
    expect(parsed.warnings).toEqual(['NCBI PhraseNotFound: zzzqqqxx', 'NCBI: No items found.']);
  });

  it('keeps the restriction and ignored-sort messages', () => {
    expect(parseESearchResult(fixture('esearch.nquire.restricted.xml'))).toMatchObject({
      retstart: 9998,
      retmax: 1,
      ids: ['12345'],
      warnings: ['NCBI: Restrictions achieved. start and count adjusted to 9998, 1'],
    });
    expect(parseESearchResult(fixture('esearch.nquire.sort-ignored.xml')).warnings).toEqual(["NCBI: Unknown sort schema 'title' ignored"]);
  });

  it('reports an <ERROR> element as an upstream error, wrapped or as the root', () => {
    expect(parseESearchResult(fixture('esearch.nquire.invalid-db.xml')).upstreamError).toBe('Invalid db name specified: nosuchdb');
    expect(parseESearchResult('<ERROR>Invalid db name specified: x</ERROR>').upstreamError).toBe('Invalid db name specified: x');
  });

  it('decodes entities in the translation and removes duplicate IDs', () => {
    const parsed = parseESearchResult('<eSearchResult><Count>3</Count><IdList><Id>1</Id><Id>1</Id><Id>2</Id></IdList><QueryTranslation>a &amp; b &lt;c&gt;</QueryTranslation></eSearchResult>');
    expect(parsed.ids).toEqual(['1', '2']);
    expect(parsed.queryTranslation).toBe('a & b <c>');
  });

  it('rejects other documents and invalid XML', () => {
    expect(() => parseESearchResult('<html></html>')).toThrow();
    expect(() => parseESearchResult('not xml at all')).toThrow();
    expect(() => parseESearchResult('<eSearchResult><Count>')).toThrow();
  });
});

describe('decodeXmlEntities', () => {
  it('decodes named, decimal, and hex references and leaves unknown ones alone', () => {
    expect(decodeXmlEntities('St&#xe4;llberg &amp; &#197;&quot;&apos;&lt;&gt; &nbsp; &#0; &#xD800;')).toBe('Ställberg & Å"\'<> &nbsp; &#0; &#xD800;');
  });
});

describe('extractSearchRecordFields', () => {
  it('reads Title, Authors/Author/Name, and the year of PubDate', () => {
    const docs = parseXmlSafe(fixture('esummary.pubmed.xml')).root.children;
    expect(extractSearchRecordFields(docs[0])).toEqual({
      title: 'Cancer & asthma: a cohort study.',
      authors: ['Athlin \u00c5', 'Smith J', 'Doe A', 'Roe B'],
      year: '2014',
    });
  });

  it('falls back from PubDate to SortPubDate to EPubDate for the year', () => {
    const doc = (inner: string) => `<DocumentSummarySet><DocumentSummary><Id>1</Id>${inner}</DocumentSummary></DocumentSummarySet>`;
    expect(fieldsOf(doc('<PubDate>2020 Jan</PubDate><SortPubDate>2019/01/01 00:00</SortPubDate>')).year).toBe('2020');
    expect(fieldsOf(doc('<PubDate></PubDate><SortPubDate>2019/01/01 00:00</SortPubDate><EPubDate>2018 Feb</EPubDate>')).year).toBe('2019');
    expect(fieldsOf(doc('<EPubDate>2018 Feb 3</EPubDate>')).year).toBe('2018');
    expect(fieldsOf(doc('<PubDate>Spring</PubDate>')).year).toBeUndefined();
    expect(fieldsOf(doc('<PubDate>12345</PubDate>')).year).toBeUndefined();
    expect(fieldsOf(doc('')).year).toBeUndefined();
  });

  it('falls back from Title to Description, Name, and Caption, and never invents values', () => {
    const doc = (inner: string) => `<DocumentSummarySet><DocumentSummary><Id>1</Id>${inner}</DocumentSummary></DocumentSummarySet>`;
    expect(fieldsOf(doc('<Title>T</Title><Description>D</Description>')).title).toBe('T');
    expect(fieldsOf(doc('<Title></Title><Description>D</Description><Name>N</Name>')).title).toBe('D');
    expect(fieldsOf(doc('<Name>N</Name><Caption>C</Caption>')).title).toBe('N');
    expect(fieldsOf(doc('<Caption>C</Caption>')).title).toBe('C');
    expect(fieldsOf(doc('<Status>0</Status>'))).toEqual({});
  });

  it('supports the older AuthorList shape and omits an empty author list', () => {
    const docs = parseXmlSafe(fixture('esummary.success.xml')).root.children[0].children;
    expect(extractSearchRecordFields(docs[0])).toEqual({ title: 'Example cancer study', authors: ['Smith J', 'Doe A'], year: '2024' });
    expect(fieldsOf('<S><D><Id>1</Id><Authors></Authors></D></S>').authors).toBeUndefined();
  });

  it('keeps markup-like title text as text (the view renders it escaped)', () => {
    const title = fieldsOf('<S><D><Id>1</Id><Title><![CDATA[<img src=x onerror=alert(1)> done]]></Title></D></S>').title;
    expect(title).toBe('<img src=x onerror=alert(1)> done');
  });
});

describe('extractSearchRecords', () => {
  it('returns records in the order of the IDs, whatever the order of the documents', () => {
    const outcome = extractSearchRecords(fixture('esummary.pubmed.xml'), ['67890', '12345']);
    expect(outcome.ok).toBe(true);
    if (outcome.ok) expect(outcome.records.map((r) => r.uid)).toEqual(['67890', '12345']);
  });

  it('identifies a document by its uid attribute when it has no Id', () => {
    const outcome = extractSearchRecords('<DocumentSummarySet><DocumentSummary uid="9"><Title>x</Title></DocumentSummary></DocumentSummarySet>', ['9']);
    expect(outcome).toEqual({ ok: true, records: [{ uid: '9', title: 'x' }] });
  });

  it('fails when documents are missing or extra, or the XML is wrong', () => {
    expect(extractSearchRecords(fixture('esummary.pubmed.xml'), ['12345']).ok).toBe(false);
    expect(extractSearchRecords(fixture('esummary.pubmed.xml'), ['12345', '67890', '1']).ok).toBe(false);
    expect(extractSearchRecords('<eSummaryResult></eSummaryResult>', ['1']).ok).toBe(false);
    expect(extractSearchRecords('<DocumentSummarySet>', ['1']).ok).toBe(false);
  });

  it('parses 100 PubMed-sized documents inside the parser limits', () => {
    const ids = Array.from({ length: 100 }, (_, i) => String(1000 + i));
    const authors = Array.from({ length: 12 }, (_, i) => `<Author><Name>A${i} B</Name><AuthType>Author</AuthType></Author>`).join('');
    const history = Array.from({ length: 4 }, () => '<PubMedPubDate><PubStatus>x</PubStatus><Date>2020/01/01</Date></PubMedPubDate>').join('');
    const docs = ids
      .map((id) => `<DocumentSummary><Id>${id}</Id><PubDate>2020 Jan</PubDate><Authors>${authors}</Authors><Title>t</Title><ArticleIds><ArticleId><IdType>a</IdType><Value>v</Value></ArticleId></ArticleIds><History>${history}</History></DocumentSummary>`)
      .join('');
    const outcome = extractSearchRecords(`<DocumentSummarySet>${docs}</DocumentSummarySet>`, ids);
    expect(outcome.ok).toBe(true);
  });
});
