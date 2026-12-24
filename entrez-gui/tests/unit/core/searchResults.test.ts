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
const fieldsOf = (xml: string, db = 'pubmed') => extractSearchRecordFields(parseXmlSafe(xml).root.children[0], db);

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
    expect(extractSearchRecordFields(docs[0], 'pubmed')).toEqual({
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
    expect(extractSearchRecordFields(docs[0], 'pubmed')).toEqual({ title: 'Example cancer study', authors: ['Smith J', 'Doe A'], year: '2024' });
    expect(fieldsOf('<S><D><Id>1</Id><Authors></Authors></D></S>').authors).toBeUndefined();
  });

  it('keeps markup-like title text as text (the view renders it escaped)', () => {
    const title = fieldsOf('<S><D><Id>1</Id><Title><![CDATA[<img src=x onerror=alert(1)> done]]></Title></D></S>').title;
    expect(title).toBe('<img src=x onerror=alert(1)> done');
  });
});

describe('extractSearchRecords', () => {
  it('returns records in the order of the IDs, whatever the order of the documents', () => {
    const outcome = extractSearchRecords(fixture('esummary.pubmed.xml'), ['67890', '12345'], 'pubmed');
    expect(outcome.ok).toBe(true);
    if (outcome.ok) expect(outcome.records.map((r) => r.uid)).toEqual(['67890', '12345'], 'pubmed');
  });

  it('identifies a document by its uid attribute when it has no Id', () => {
    const outcome = extractSearchRecords('<DocumentSummarySet><DocumentSummary uid="9"><Title>x</Title></DocumentSummary></DocumentSummarySet>', ['9'], 'pubmed');
    expect(outcome).toEqual({ ok: true, records: [{ uid: '9', title: 'x' }] });
  });

  it('fails when documents are missing or extra, or the XML is wrong', () => {
    expect(extractSearchRecords(fixture('esummary.pubmed.xml'), ['12345'], 'pubmed').ok).toBe(false);
    expect(extractSearchRecords(fixture('esummary.pubmed.xml'), ['12345', '67890', '1'], 'pubmed').ok).toBe(false);
    expect(extractSearchRecords('<eSummaryResult></eSummaryResult>', ['1'], 'pubmed').ok).toBe(false);
    expect(extractSearchRecords('<DocumentSummarySet>', ['1'], 'pubmed').ok).toBe(false);
  });

  it('parses 100 PubMed-sized documents inside the parser limits', () => {
    const ids = Array.from({ length: 100 }, (_, i) => String(1000 + i));
    const authors = Array.from({ length: 12 }, (_, i) => `<Author><Name>A${i} B</Name><AuthType>Author</AuthType></Author>`).join('');
    const history = Array.from({ length: 4 }, () => '<PubMedPubDate><PubStatus>x</PubStatus><Date>2020/01/01</Date></PubMedPubDate>').join('');
    const docs = ids
      .map((id) => `<DocumentSummary><Id>${id}</Id><PubDate>2020 Jan</PubDate><Authors>${authors}</Authors><Title>t</Title><ArticleIds><ArticleId><IdType>a</IdType><Value>v</Value></ArticleId></ArticleIds><History>${history}</History></DocumentSummary>`)
      .join('');
    const outcome = extractSearchRecords(`<DocumentSummarySet>${docs}</DocumentSummarySet>`, ids, 'pubmed');
    expect(outcome.ok).toBe(true);
  });
});

describe('titles of databases without a generic title field', () => {
  const wrap = (inner: string) => `<DocumentSummarySet><DocumentSummary><Id>1</Id>${inner}</DocumentSummary></DocumentSummarySet>`;
  const records = (name: string, db: string, ids: string[]) => {
    const outcome = extractSearchRecords(fixture(`esummary.${name}.xml`), ids, db);
    if (!outcome.ok) throw new Error(outcome.reason);
    return outcome.records;
  };

  it('sra: ExpXml/Summary/Title', () => {
    expect(records('sra', 'sra', ['48187094'])).toEqual([
      { uid: '48187094', title: 'Characterization of Nasal Polyposis with or without asthma by a multi-omics approach' },
    ]);
  });

  it('gds: the lower-case title, never the title of a nested sample', () => {
    expect(records('gds', 'gds', ['200295572'])[0].title).toBe('Influenza A virus persistently affects the lung macrophage pool');
    expect(fieldsOf(wrap('<Samples><Sample><Title>whole lung, rep 1</Title></Sample></Samples>'), 'gds')).toEqual({});
  });

  it('clinvar: title with decoded entities', () => {
    expect(records('clinvar', 'clinvar', ['5043810'])[0].title).toBe('NM_005901.6(SMAD2):c.866C>T (p.Thr289Ile)');
  });

  it('taxonomy: ScientificName', () => {
    expect(records('taxonomy', 'taxonomy', ['2813598'])[0].title).toBe('unclassified Homo');
  });

  it('assembly: AssemblyName and Organism joined, or whichever exists', () => {
    expect(records('assembly', 'assembly', ['103969278'])[0].title).toBe('ASM62124856v1 \u00b7 Influenza A virus (viruses)');
    expect(fieldsOf(wrap('<AssemblyName>A1</AssemblyName><Organism></Organism>'), 'assembly').title).toBe('A1');
    expect(fieldsOf(wrap('<Organism>Mus musculus</Organism>'), 'assembly').title).toBe('Mus musculus');
    expect(fieldsOf(wrap('<Taxid>1</Taxid>'), 'assembly')).toEqual({});
  });

  it('pccompound: first synonym, then IUPACName, then MolecularFormula', () => {
    expect(records('pccompound', 'pccompound', ['2244'])[0].title).toBe('aspirin');
    expect(fieldsOf(wrap('<SynonymList><string> </string><string>second</string></SynonymList><IUPACName>iupac</IUPACName>'), 'pccompound').title).toBe('second');
    expect(fieldsOf(wrap('<SynonymList></SynonymList><IUPACName>iupac</IUPACName><MolecularFormula>C9H8O4</MolecularFormula>'), 'pccompound').title).toBe('iupac');
    expect(fieldsOf(wrap('<MolecularFormula>C9H8O4</MolecularFormula>'), 'pccompound').title).toBe('C9H8O4');
  });

  it('gap: the name of the record by object type, never the parent study name', () => {
    const recs = records('gap', 'gap', ['2006890', '2012972', '2012967', '2007645', '1800460']);
    expect(recs.map((r) => r.title)).toEqual([
      'NHLBI TOPMed: The Cleveland Family Study (CFS)',
      'TOPMed_WGS_GALAI_Subject_Phenotypes',
      'SMOKE_CURRENT',
      'TOPMed Whole Genome Sequencing Methods: Freeze 8',
      'Genome-Wide Associations Of The Human Gut Microbiota-Genus_Finegoldia-Winter',
    ]);
    const parentOnly = '<d_object_type>dataset</d_object_type><d_dataset_results><d_dataset_parent><d_parent_id_and_name><d_parent_name>Parent study</d_parent_name></d_parent_id_and_name></d_dataset_parent></d_dataset_results>';
    expect(fieldsOf(wrap(parentOnly), 'gap')).toEqual({});
    // A name block of another object type is not used.
    expect(fieldsOf(wrap('<d_object_type>dataset</d_object_type><d_study_results><d_study_name>S</d_study_name></d_study_results>'), 'gap')).toEqual({});
    expect(fieldsOf(wrap('<d_object_type>other</d_object_type><d_study_results><d_study_name>S</d_study_name></d_study_results>'), 'gap')).toEqual({});
  });

  it.each([
    ['mesh', '68001250', 'Asthma, Exercise-Induced'],
    ['bioproject', '1564951', 'Characterization of Nasal Polyposis with or without asthma by a multi-omics approach'],
    ['structure', '289546', 'Human CI-M6PR/IGF2R (cation-independent mannose-6-phosphate receptor) cryo-EM structure low pH conformation'],
    ['gtr', '586766', 'Asthma, nocturnal, susceptibility to, 600807, Autosomal dominant (ADRB2 gene) (Sequence Analysis-All Coding Exons) (Postnatal)'],
    ['pcassay', '1805022', 'Cell adhesion assay to SW480 from US Patent US10836720-B2: "Inhibitors of integrin alpha 5 beta 1 and methods of use"'],
    ['pcsubstance', '534375184', 'Aspirin Trelamine'],
    ['geoprofiles', '120895654', 'Lung eosinophil response to allergen challenge'],
    ['grasp', '7860345', 'Identification of IL6R and chromosome 11q13.5 as risk loci for asthma.'],
    ['protfam', '517013', 'phosphatidylinositol transfer family protein'],
    ['proteinclusters', '6124605', 'guanylate kinase'],
    ['nlmcatalog', '272407', 'The Washington manual pulmonary medicine subspecialty consult'],
    ['orgtrack', '506671', 'PrimBio Research Institute'],
    ['annotinfo', '468494', 'RS_2023_10 \u00b7 Homo sapiens'],
  ])('%s: the title of a real summary', (db, uid, title) => {
    expect(records(db, db, [uid])).toEqual([{ uid, title }]);
  });

  it('biocollections: institution and collection, once when they are equal', () => {
    expect(records('biocollections', 'biocollections', ['107890', '107861']).map((r) => r.title)).toEqual([
      'University of California, Riverside \u00b7 Earth Sciences Museum',
      'Essig Museum of Entomology, University of California at Berkeley \u00b7 Essig Museum of Entomology',
    ]);
    expect(fieldsOf(wrap('<iname>Museum</iname><cname>Museum</cname>'), 'biocollections').title).toBe('Museum');
  });

  it('falls back to the generic fields when the specific path is empty, then omits the title', () => {
    expect(fieldsOf(wrap('<ScientificName></ScientificName><Description>D</Description>'), 'taxonomy').title).toBe('D');
    expect(fieldsOf(wrap('<title> </title><Title>T</Title>'), 'clinvar').title).toBe('T');
    expect(fieldsOf(wrap('<Status>active</Status>'), 'taxonomy')).toEqual({});
  });

  it('caps a title at 1024 characters', () => {
    expect(fieldsOf(wrap(`<ScientificName>${'x'.repeat(2000)}</ScientificName>`), 'taxonomy').title).toHaveLength(1024);
  });

  it('leaves other databases unchanged: the table is not applied to them', () => {
    expect(fieldsOf(wrap('<title>lower</title><ScientificName>Sci</ScientificName>'), 'gene')).toEqual({});
    expect(fieldsOf(wrap('<title>lower</title><Title>Upper</Title>'), 'pubmed').title).toBe('Upper');
    expect(fieldsOf(wrap('<ScientificName>Sci</ScientificName>'), 'toString')).toEqual({});
  });
});
