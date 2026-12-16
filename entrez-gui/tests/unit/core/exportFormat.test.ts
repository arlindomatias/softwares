import { describe, it, expect } from 'vitest';
import { formatExportContent, sanitizeExportFilename } from '../../../src/core/export/formatExport';

describe('export formatter', () => {
  it('formats JSON from structured object', () => {
    const out = formatExportContent({ stdout: 'raw', stderr: '', structured: { rows: [{ a: 1 }] }, format: 'json', includeStderr: false });
    expect(JSON.parse(out)).toEqual({ rows: [{ a: 1 }] });
  });

  it('includes stderr only when requested', () => {
    const out = formatExportContent({ stdout: 'hello', stderr: 'err', structured: undefined, format: 'txt', includeStderr: true });
    expect(out).toContain('hello');
    expect(out).toContain('# stderr');
    expect(out).toContain('err');
    const out2 = formatExportContent({ stdout: 'hello', stderr: 'err', structured: undefined, format: 'txt', includeStderr: false });
    expect(out2).not.toContain('# stderr');
  });

  it('formats CSV/TSV with escaping', () => {
    const structured = { rows: [{ name: 'a,b', note: 'line\nbreak' }, { name: 'c"d', note: 'ok' }] };
    const csv = formatExportContent({ stdout: '', stderr: '', structured, format: 'csv', includeStderr: false });
    expect(csv.split('\n')[0]).toContain('name');
    expect(csv).toContain('"a,b"');
    expect(csv).toContain('"c""d"');

    const tsv = formatExportContent({ stdout: '', stderr: '', structured, format: 'tsv', includeStderr: false });
    expect(tsv).toContain('\t');
    expect(tsv).not.toContain('line\nbreak\t'); // newline sanitized in TSV
  });

  it('sanitizes filename to base name', () => {
    expect(sanitizeExportFilename('../evil/path/name.xml')).toBe('name.xml');
    expect(sanitizeExportFilename('..\\..\\bad')).toBe('bad');
    expect(sanitizeExportFilename('')).toBe('export');
  });

  it('produces golden-style expected txt/xml/csv/tsv/json content', () => {
    const structured = { rows: [{ id: '1', name: 'alpha' }, { id: '2', name: 'beta' }] };
    expect(formatExportContent({ stdout: '<r/>' , stderr: '', structured, format: 'xml', includeStderr: false })).toBe('<r/>');
    expect(formatExportContent({ stdout: 'plain', stderr: '', structured, format: 'txt', includeStderr: false })).toBe('plain');
    expect(formatExportContent({ stdout: 'ignored', stderr: '', structured, format: 'csv', includeStderr: false })).toBe('id,name\n1,alpha\n2,beta');
    expect(formatExportContent({ stdout: 'ignored', stderr: '', structured, format: 'tsv', includeStderr: false })).toBe('id\tname\n1\talpha\n2\tbeta');
    expect(formatExportContent({ stdout: 'ignored', stderr: '', structured, format: 'json', includeStderr: false })).toBe(JSON.stringify(structured, null, 2));
  });
});
