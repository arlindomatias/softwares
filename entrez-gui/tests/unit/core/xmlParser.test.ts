import { describe, it, expect } from 'vitest';
import { readFileSync } from 'node:fs';
import { parseEntrezText, detectUpstreamError, XmlParseError, parseXmlSafe } from '../../../src/core/parser/xml';
import type { ParserSchema } from '../../../src/shared/parser';

const fx = (name: string) => readFileSync(`tests/fixtures/core/${name}`, 'utf8');

describe('XML parser', () => {
  it('parses esearch success XML', () => {
    const out = parseEntrezText(fx('esearch.success.xml'), 'esearch');
    expect(out.schema).toBe('esearch');
    expect(out.view.kind).toBe('table');
    if (out.view.kind === 'table') {
      expect(out.view.table.rows.length).toBe(2);
      expect(out.view.table.rows[0].Id).toBe('12345');
    }
  });

  it('parses esearch history XML', () => {
    const out = parseEntrezText(fx('esearch.history.xml'), 'esearch');
    expect(out.schema).toBe('esearch');
    expect(out.recordCount).toBe(2);
  });

  it('parses esummary XML', () => {
    const out = parseEntrezText(fx('esummary.success.xml'), 'esummary');
    expect(out.schema).toBe('esummary');
    expect(out.view.kind).toBe('table');
    if (out.view.kind === 'table') {
      expect(out.view.table.rows.length).toBe(1);
      const row = out.view.table.rows[0] as Record<string, unknown>;
      expect(String(row.uid)).toBe('12345');
    }
  });

  it('parses elink XML', () => {
    const out = parseEntrezText(fx('elink.success.xml'), 'elink');
    expect(out.schema).toBe('elink');
    expect(out.view.kind).toBe('table');
  });

  it('parses FASTA as raw view', () => {
    const out = parseEntrezText(fx('efetch.fasta.txt'));
    expect(out.schema).toBe('fasta');
    expect(out.view.kind).toBe('raw');
    if (out.view.kind === 'raw') {
      expect(out.view.format).toBe('fasta');
      expect(out.view.preview).toContain('>seq1');
    }
    expect(out.recordCount).toBe(2);
  });

  it('parses GenBank as raw view', () => {
    const out = parseEntrezText(fx('efetch.genbank.txt'));
    expect(out.schema).toBe('genbank');
    expect(out.view.kind).toBe('raw');
  });

  it('rejects malformed XML', () => {
    expect(() => parseXmlSafe(fx('xml.malformed.xml'))).toThrow(XmlParseError);
  });

  it('rejects entity attack XML', () => {
    expect(() => parseXmlSafe(fx('xml.entity-attack.xml'))).toThrow(XmlParseError);
  });

  it('detects rate limit / upstream error', () => {
    expect(detectUpstreamError('API rate limit exceeded')).toEqual({ code: 'RATE_LIMITED', message: 'NCBI rate limit exceeded' });
    expect(detectUpstreamError('<eSearchResult><ERROR>Empty id list - nothing todo</ERROR></eSearchResult>')?.code).toBe('UPSTREAM_ERROR');
  });

  it('enforces node count and depth limits', () => {
    const deep = '<a>' + '<b>'.repeat(70) + 'x' + '</b>'.repeat(70) + '</a>';
    expect(() => parseXmlSafe(deep)).toThrow(XmlParseError);
    const many = '<root>' + Array.from({ length: 21000 }, (_, i) => `<n>${i}</n>`).join('') + '</root>';
    expect(() => parseXmlSafe(many)).toThrow(/node limit/i);
  });

  it('truncates columns/rows/cells and bounds warnings', () => {
    // Over the column, row, and cell limits; only the first cell is oversized.
    const cols = Array.from({ length: 120 }, (_, i) => `<c${i}>${'x'.repeat(i === 0 ? 70000 : 5)}</c${i}>`).join('');
    const rows = Array.from({ length: 30 }, () => `<row>${cols}</row>`).join('');
    const out = parseEntrezText(`<root>${rows}</root>`, undefined, 10);
    expect(out.view.kind).toBe('table');
    if (out.view.kind === 'table') {
      expect(out.view.table.columns.length).toBeLessThanOrEqual(100);
      expect(out.view.table.rows.length).toBeLessThanOrEqual(10);
      expect(out.view.table.truncated).toBe(true);
      const first = out.view.table.rows[0] as Record<string, unknown>;
      const some = String(first[Object.keys(first)[0]] ?? '');
      expect(some.length).toBeLessThanOrEqual(65536);
    }
    expect(out.warnings.length).toBeLessThanOrEqual(32);
    expect(out.warnings.every((w) => w.length <= 256)).toBe(true);
  });

  it('every ParserSchema hint yields matching schema name', () => {
    const samples: Array<[string, string]> = [
      ['esearch', fx('esearch.success.xml')],
      ['esummary', fx('esummary.success.xml')],
      ['efetch-pubmed', fx('efetch.pubmed.xml')],
      ['efetch-docsum', '<eSummaryResult><DocSum><Id>1</Id></DocSum></eSummaryResult>'],
      ['efetch-insdseq', fx('efetch.insdseq.xml')],
      ['efetch-taxonomy', '<TaxaSet><Taxon><TaxId>1</TaxId></Taxon></TaxaSet>'],
      ['elink', fx('elink.success.xml')],
      ['elinks', fx('elinks.success.xml')],
      ['epost', fx('epost.success.xml')],
      ['generic-xml', '<WeirdRoot><Foo>1</Foo></WeirdRoot>'],
      ['fasta', fx('efetch.fasta.txt')],
      ['genbank', fx('efetch.genbank.txt')],
      ['text', 'just text'],
    ];
    for (const [schema, text] of samples) {
      const out = parseEntrezText(text, schema as ParserSchema);
      expect(out.schema).toBe(schema);
    }
  });
});
