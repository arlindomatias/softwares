import { describe, it, expect } from 'vitest';
import * as fs from 'node:fs';
import * as path from 'node:path';
import { parseEntrezText, detectUpstreamError, parseXmlSafe } from '../../../src/core/parser/xml';

const fx = (name: string) => fs.readFileSync(path.resolve(__dirname, '../../fixtures/core', name), 'utf8');

describe('parser/upstream', () => {
  it('detects upstream error fixture as UPSTREAM_ERROR', () => {
    const text = fx('esearch.upstream-error.txt');
    const err = detectUpstreamError(text);
    expect(err).not.toBeNull();
    expect(err?.code).toBe('UPSTREAM_ERROR');
  });

  it('detects rate limit', () => {
    const err = detectUpstreamError('API rate limit exceeded');
    expect(err?.code).toBe('RATE_LIMITED');
  });

  it('parses malformed xml as INVALID_XML', () => {
    expect(() => parseXmlSafe(fx('xml.malformed.xml'))).toThrow();
  });

  it('rejects entity attack xml', () => {
    expect(() => parseXmlSafe(fx('xml.entity-attack.xml'))).toThrow();
  });

  it('unknown root returns generic tree view', () => {
    const out = parseEntrezText('<WeirdRoot><Foo>1</Foo></WeirdRoot>');
    expect(out.schema).toBe('generic-xml');
    expect(out.view.kind).toBe('tree');
  });

  it('detects network errors as NETWORK_ERROR', () => {
    expect(detectUpstreamError('curl: (6) Could not resolve host: eutils.ncbi.nlm.nih.gov')?.code).toBe('NETWORK_ERROR');
    expect(detectUpstreamError('Failed to connect to eutils.ncbi.nlm.nih.gov port 443: Connection refused')?.code).toBe('NETWORK_ERROR');
  });

  it('maps esummary fixture with repeated Author fields and unknown ExtraUnknown preserved', () => {
    const out = parseEntrezText(fx('esummary.success.xml'), 'esummary');
    expect(out.schema).toBe('esummary');
    expect(out.view.kind).toBe('table');
    if (out.view.kind === 'table') {
      expect(out.view.table.rows).toHaveLength(1);
      const row = out.view.table.rows[0] as Record<string, unknown>;
      expect(row.uid).toBe('12345');
      const authorList = row.AuthorList as Record<string, unknown>;
      expect(Array.isArray(authorList.Author)).toBe(true);
      expect((authorList.Author as unknown[]).length).toBe(2);
      expect(row.ExtraUnknown).toBe('kept-as-generic');
    }
  });

  it('parses efetch pubmed fixture into flattened rows', () => {
    const out = parseEntrezText(fx('efetch.pubmed.xml'), 'efetch-pubmed');
    expect(out.schema).toBe('efetch-pubmed');
    expect(out.view.kind).toBe('table');
    if (out.view.kind === 'table') {
      const row = out.view.table.rows[0] as Record<string, unknown>;
      expect(row.pmid).toBe('12345');
      expect(String(row.title)).toContain('Example cancer study');
      expect(Array.isArray(row.authors)).toBe(true);
      expect(String(row.abstract)).toContain('short abstract');
    }
  });

  it('parses elink fixture into grouped rows and elinks into LinkInfo rows', () => {
    const out = parseEntrezText(fx('elink.success.xml'), 'elink');
    expect(out.schema).toBe('elink');
    if (out.view.kind === 'table') {
      expect(out.view.table.rows.length).toBe(2);
      const targets = out.view.table.rows.map((r) => (r as Record<string, unknown>).DbTo);
      expect(targets).toContain('pubmed');
      expect(targets).toContain('pmc');
    }
    const elinks = parseEntrezText(fx('elinks.success.xml'), 'elinks');
    expect(elinks.schema).toBe('elinks');
    if (elinks.view.kind === 'table') {
      expect(elinks.view.table.rows.map((r) => (r as Record<string, unknown>).DbTo)).toEqual(['pmc', 'protein']);
    }
  });

  it('detects INSDSeq/GBSeq roots as efetch-insdseq and parses genbank/fasta record counts', () => {
    expect(parseEntrezText(fx('efetch.insdseq.xml')).schema).toBe('efetch-insdseq');
    expect(parseEntrezText('<INSDSeq><INSDSeq_locus>X</INSDSeq_locus></INSDSeq>').schema).toBe('efetch-insdseq');
    const fasta = parseEntrezText(fx('efetch.fasta.txt'));
    expect(fasta.schema).toBe('fasta');
    expect(fasta.recordCount).toBe(2);
    const gb = parseEntrezText(fx('efetch.genbank.txt'));
    expect(gb.schema).toBe('genbank');
    expect(gb.recordCount).toBe(2);
  });
});
