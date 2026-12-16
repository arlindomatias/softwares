import { describe, it, expect } from 'vitest';
import {
  IpcRequestEnvelopeSchema,
  SearchPayloadSchema,
  SummaryPayloadSchema,
  EpostPayloadSchema,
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

describe('emptyPayloadSchema', () => {
  it('accepts an empty object and rejects unknown keys', () => {
    expect(emptyPayloadSchema.safeParse({}).success).toBe(true);
    expect(emptyPayloadSchema.safeParse({ a: 1 }).success).toBe(false);
  });
});
