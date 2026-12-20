import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { parseEntrezText } from '../../../src/core/parser/xml';
import {
  NO_RECORDS_WARNING,
  isRecordlessFetchOutput,
  missingIdsWarning,
  missingRequestedIds,
} from '../../../src/core/parser/fetchOutput';
import { parseFreeCommand } from '../../../src/core/freeCommand/parser';
import { PRESETS } from '../../../src/renderer/lib/freeCommandPresets';

const fx = (name: string) => readFileSync(`tests/fixtures/core/${name}`, 'utf8');

const NCBI_EMPTY_XML =
  '<?xml version="1.0" encoding="UTF-8" ?>\n' +
  '<!DOCTYPE PubmedArticleSet PUBLIC "-//NLM//DTD PubMedArticle, 1st January 2024//EN" "https://dtd.nlm.nih.gov/ncbi/pubmed/out/pubmed_240101.dtd">\n';

describe('isRecordlessFetchOutput', () => {
  it('flags empty and whitespace-only output', () => {
    expect(isRecordlessFetchOutput('')).toBe(true);
    expect(isRecordlessFetchOutput(' \n\t\r\n')).toBe(true);
  });

  it('flags output that only holds list numbering', () => {
    expect(isRecordlessFetchOutput('1. \n')).toBe(true);
    expect(isRecordlessFetchOutput('1.\n\n2. \n')).toBe(true);
  });

  it('flags a record-less XML document (declaration and DOCTYPE only)', () => {
    expect(isRecordlessFetchOutput(NCBI_EMPTY_XML)).toBe(true);
    expect(isRecordlessFetchOutput('<?xml version="1.0"?>\n<!-- none -->\n')).toBe(true);
  });

  it('flags an empty PubmedArticleSet root', () => {
    expect(isRecordlessFetchOutput(`${NCBI_EMPTY_XML}<PubmedArticleSet></PubmedArticleSet>\n`)).toBe(true);
    expect(isRecordlessFetchOutput('<PubmedArticleSet/>')).toBe(true);
  });

  it('never flags output with real content', () => {
    expect(isRecordlessFetchOutput(fx('efetch.pubmed.xml'))).toBe(false);
    expect(isRecordlessFetchOutput(fx('efetch.fasta.txt'))).toBe(false);
    expect(isRecordlessFetchOutput(fx('efetch.genbank.txt'))).toBe(false);
    expect(isRecordlessFetchOutput('1. Author A. Title of a paper.\n')).toBe(false);
    expect(isRecordlessFetchOutput('1. \n\nPMID: 12345\n')).toBe(false);
    expect(isRecordlessFetchOutput('<PubmedArticleSet><PubmedArticle/></PubmedArticleSet>')).toBe(false);
    expect(isRecordlessFetchOutput('<a><b></a>')).toBe(false);
    expect(isRecordlessFetchOutput('0')).toBe(false);
  });

  it('keeps the warning text exact', () => {
    expect(NO_RECORDS_WARNING).toBe('NCBI returned no records for this request. Check the IDs and the database.');
  });
});

describe('missingRequestedIds', () => {
  it('lists requested IDs absent from the found set, once each', () => {
    expect(missingRequestedIds(['1', '2', '3', '2'], new Set(['1']), '<PMID>1</PMID>')).toEqual(['2', '3']);
  });

  it('counts an ID as present when the raw XML holds it as an element value', () => {
    expect(missingRequestedIds(['1', '2'], new Set(['1']), '<PMID>1</PMID><BookDocument><PMID>2</PMID></BookDocument>')).toEqual([]);
  });

  it('names at most 10 IDs in the warning', () => {
    const ids = Array.from({ length: 12 }, (_, i) => String(100 + i));
    expect(missingIdsWarning(ids)).toBe(
      'NCBI returned no record for 12 requested IDs: 100, 101, 102, 103, 104, 105, 106, 107, 108, 109 and 2 more.',
    );
    expect(missingIdsWarning(['7'])).toBe('NCBI returned no record for 1 requested ID: 7.');
  });
});

describe('raw record counts', () => {
  it('counts both FASTA records and both GenBank records', () => {
    expect(parseEntrezText(fx('efetch.fasta.txt')).recordCount).toBe(2);
    expect(parseEntrezText(fx('efetch.genbank.txt')).recordCount).toBe(2);
  });

  it('counts GenBank records when the last // has no trailing newline or the file ends after //', () => {
    const gb = fx('efetch.genbank.txt');
    expect(parseEntrezText(gb.trimEnd()).recordCount).toBe(2);
    expect(parseEntrezText(`${gb}\n\n`).recordCount).toBe(2);
    expect(parseEntrezText('LOCUS       A  1 bp\n//\n').recordCount).toBe(1);
  });
});

describe('Free Command presets', () => {
  it('has the timed presets with the exact texts', () => {
    const byId = Object.fromEntries(PRESETS.map((p) => [p.id, p.text]));
    expect(byId.summarize).toBe(
      'esearch -db pubmed -query asthma -datetype pdat -mindate 2024/01 -maxdate 2024/01 | efetch -format uid -start 1 -stop 20 | esummary -db pubmed',
    );
    expect(byId.fasta).toBe(
      'esearch -db protein -query "insulin [PROT] AND human [ORGN]" | efetch -db protein -format fasta -start 1 -stop 5',
    );
    expect(byId.titles).toBe(
      'esearch -db pubmed -query asthma -datetype pdat -mindate 2024/01 -maxdate 2024/01 | efetch -format uid -start 1 -stop 10 | esummary -db pubmed | xtract -pattern DocumentSummary -element Title',
    );
    expect(byId.links).toBe('einfo -db pubmed');
  });

  it.each(PRESETS.map((p) => [p.id, p.text] as const))('preset %s passes the real parser', (_id, text) => {
    const preview = parseFreeCommand(text);
    expect(preview.stages.length).toBeGreaterThan(0);
  });

  it('keeps the quoted protein query as one argv token', () => {
    const preview = parseFreeCommand(PRESETS.find((p) => p.id === 'fasta')!.text);
    expect(preview.stages[0].argv).toContain('insulin [PROT] AND human [ORGN]');
  });
});
