import { describe, it, expect } from 'vitest';
import {
  IpcRequestEnvelopeSchema,
  SearchPayloadSchema,
  SummaryPayloadSchema,
  FetchPayloadSchema,
  EpostPayloadSchema,
  LinksPayloadSchema,
  emptyPayloadSchema,
} from '../../../../src/shared/schemas';
import { parseIpcEnvelope } from '../../../../src/core/ipc/validate';

const validEnvelope = {
  apiVersion: 1,
  requestId: 'req_12345678',
  payload: {},
};

describe('IpcRequestEnvelopeSchema', () => {
  it('accepts a valid envelope', () => {
    const result = IpcRequestEnvelopeSchema.safeParse(validEnvelope);
    expect(result.success).toBe(true);
  });

  it('rejects unknown top-level keys', () => {
    const result = IpcRequestEnvelopeSchema.safeParse({ ...validEnvelope, extra: 1 });
    expect(result.success).toBe(false);
  });

  it('rejects wrong apiVersion', () => {
    const result = IpcRequestEnvelopeSchema.safeParse({ ...validEnvelope, apiVersion: 2 });
    expect(result.success).toBe(false);
  });

  it('rejects bad requestId', () => {
    const result = IpcRequestEnvelopeSchema.safeParse({ ...validEnvelope, requestId: 'bad id' });
    expect(result.success).toBe(false);
  });
});

describe('parseIpcEnvelope helper', () => {
  it('parses valid envelope', () => {
    const result = parseIpcEnvelope(validEnvelope);
    expect(result.ok).toBe(true);
  });

  it('fails on invalid envelope', () => {
    const result = parseIpcEnvelope({ apiVersion: 1 });
    expect(result.ok).toBe(false);
  });
});

describe('SearchPayloadSchema', () => {
  it('accepts a valid search payload', () => {
    const result = SearchPayloadSchema.safeParse({
      db: 'pubmed',
      term: 'insulin AND rodents',
    });
    expect(result.success).toBe(true);
  });

  it('rejects unknown payload keys', () => {
    const result = SearchPayloadSchema.safeParse({ db: 'pubmed', term: 'x', bogus: 1 });
    expect(result.success).toBe(false);
  });

  it('rejects missing term', () => {
    const result = SearchPayloadSchema.safeParse({ db: 'pubmed' });
    expect(result.success).toBe(false);
  });

  it('rejects invalid db', () => {
    const result = SearchPayloadSchema.safeParse({ db: 'PubMed', term: 'x' });
    expect(result.success).toBe(false);
  });
});

describe('SummaryPayloadSchema cross-field rule', () => {
  it('accepts ids only', () => {
    const result = SummaryPayloadSchema.safeParse({ db: 'pubmed', ids: ['123'] });
    expect(result.success).toBe(true);
  });

  it('accepts webEnv + queryKey', () => {
    const result = SummaryPayloadSchema.safeParse({ db: 'pubmed', webEnv: 'env', queryKey: 1 });
    expect(result.success).toBe(true);
  });

  it('rejects neither ids nor history', () => {
    const result = SummaryPayloadSchema.safeParse({ db: 'pubmed' });
    expect(result.success).toBe(false);
  });
});

describe('EpostPayloadSchema', () => {
  it('requires ids', () => {
    const result = EpostPayloadSchema.safeParse({ db: 'pubmed' });
    expect(result.success).toBe(false);
  });

  it('accepts ids', () => {
    const result = EpostPayloadSchema.safeParse({ db: 'pubmed', ids: ['1'] });
    expect(result.success).toBe(true);
  });
});

describe('LinksPayloadSchema', () => {
  it('accepts available mode with db only (no ids/history required)', () => {
    const result = LinksPayloadSchema.safeParse({ db: 'pubmed', mode: 'available' });
    expect(result.success).toBe(true);
  });

  it('accepts available mode when ids/webEnv/queryKey are supplied (ignored by contract)', () => {
    const result = LinksPayloadSchema.safeParse({
      db: 'pubmed',
      mode: 'available',
      ids: ['12345'],
      webEnv: 'env',
      queryKey: 1,
    });
    expect(result.success).toBe(true);
  });

  it('rejects target mode when targetDb is missing', () => {
    const result = LinksPayloadSchema.safeParse({ db: 'pubmed', mode: 'target', ids: ['1'] });
    expect(result.success).toBe(false);
    if (!result.success) {
      expect(result.error.issues.some((i) => i.path.join('.') === 'targetDb')).toBe(true);
    }
  });

  it('rejects non-available modes when ids/history are missing', () => {
    expect(LinksPayloadSchema.safeParse({ db: 'pubmed', mode: 'neighbors' }).success).toBe(false);
    expect(LinksPayloadSchema.safeParse({ db: 'pubmed', mode: 'cited' }).success).toBe(false);
    expect(LinksPayloadSchema.safeParse({ db: 'pubmed', mode: 'cites' }).success).toBe(false);
    expect(LinksPayloadSchema.safeParse({ db: 'pubmed', mode: 'target', targetDb: 'pmc' }).success).toBe(false);
  });

  it('rejects unknown mode', () => {
    const result = LinksPayloadSchema.safeParse({ db: 'pubmed', mode: 'bogus', ids: ['1'] });
    expect(result.success).toBe(false);
  });
});

describe('emptyPayloadSchema', () => {
  it('accepts an empty object and rejects unknown keys', () => {
    expect(emptyPayloadSchema.safeParse({}).success).toBe(true);
    expect(emptyPayloadSchema.safeParse({ a: 1 }).success).toBe(false);
  });
});

describe('FetchPayloadSchema', () => {
  it('accepts every exact valid FetchFormat literal and rejects unknown format', () => {
    // Exact FetchFormat literals from docs/contracts.md and src/shared/app.ts.
    const formats = [
      'abstract',
      'apa',
      'docsum',
      'fasta',
      'gb',
      'gbc',
      'medline',
      'native',
      'pubmed',
      'text',
      'xml',
    ] as const;

    for (const format of formats) {
      const result = FetchPayloadSchema.safeParse({ db: 'pubmed', ids: ['1'], format });
      expect(result.success).toBe(true);
    }

    const bogus = FetchPayloadSchema.safeParse({ db: 'pubmed', ids: ['1'], format: 'bogus' });
    expect(bogus.success).toBe(false);
  });
});
