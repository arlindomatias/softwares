import { describe, it, expect, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { createMemorySecretsBackend, createSafeStorageBackend, getSecretStatus } from '../../../src/main/services/secretsService';
import { redactSecrets, normalizeError, redactSecretValues } from '../../../src/core/redaction';

const tmpDirs: string[] = [];
const makeTmp = (): string => {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'entrez-gui-secrets-'));
  tmpDirs.push(d);
  return d;
};

afterEach(() => {
  for (const d of tmpDirs.splice(0)) {
    try { fs.rmSync(d, { recursive: true, force: true }); } catch { /* ignore */ }
  }
});

describe('memory secrets backend', () => {
  it('reports memory-only backend and no secrets initially', async () => {
    const backend = createMemorySecretsBackend();
    const status = await getSecretStatus(backend);
    expect(status).toEqual({
      apiKeyPresent: false,
      emailPresent: false,
      backend: 'memory-only',
      persisted: false,
    });
  });

  it('stores and clears secrets without exposing them in status', async () => {
    const backend = createMemorySecretsBackend();
    const afterSet = await backend.set({ apiKey: 'SECRET-SENTINEL', email: 'user@example.com' });
    expect(afterSet.apiKeyPresent).toBe(true);
    expect(afterSet.emailPresent).toBe(true);
    expect(afterSet.persisted).toBe(false);
    expect(afterSet.backend).toBe('memory-only');
    expect(JSON.stringify(afterSet)).not.toContain('SECRET-SENTINEL');
    expect(JSON.stringify(afterSet)).not.toContain('user@example.com');

    const afterClear = await backend.clear();
    expect(afterClear.apiKeyPresent).toBe(false);
    expect(afterClear.emailPresent).toBe(false);
  });

  it('exposes internal values only via main-only accessor', async () => {
    const backend = createMemorySecretsBackend();
    await backend.set({ apiKey: 'SENTINEL_API_KEY_DO_NOT_LEAK', email: 'SENTINEL_EMAIL_DO_NOT_LEAK@example.com' });
    const values = await backend.getSecretValues();
    expect(values.apiKey).toBe('SENTINEL_API_KEY_DO_NOT_LEAK');
    expect(values.email).toBe('SENTINEL_EMAIL_DO_NOT_LEAK@example.com');
    // status still has no values
    const status = await backend.getStatus();
    expect(JSON.stringify(status)).not.toContain('SENTINEL_API_KEY_DO_NOT_LEAK');
  });
});

describe('safeStorage secrets backend', () => {
  it('creates encrypted secrets.bin via safeStorage test double, atomic write, no plaintext file content', async () => {
    const dir = makeTmp();
    const filePath = path.join(dir, 'secrets.bin');
    const safeStorage = {
      isEncryptionAvailable: () => true,
      encryptString: (plainText: string) => Buffer.from(`ENC:${Buffer.from(plainText, 'utf8').toString('base64')}`, 'utf8'),
      decryptString: (encrypted: Buffer) => {
        const s = encrypted.toString('utf8');
        if (!s.startsWith('ENC:')) throw new Error('bad ciphertext');
        return Buffer.from(s.slice(4), 'base64').toString('utf8');
      },
    };
    const backend = createSafeStorageBackend({ filePath, safeStorage, backendKind: 'keychain' });
    const status = await backend.set({ apiKey: 'SENTINEL_API_KEY_DO_NOT_LEAK', email: 'SENTINEL_EMAIL_DO_NOT_LEAK@example.com' });
    expect(status).toEqual({ apiKeyPresent: true, emailPresent: true, backend: 'keychain', persisted: true });

    // file exists
    expect(fs.existsSync(filePath)).toBe(true);
    const raw = fs.readFileSync(filePath, 'utf8');
    expect(raw).not.toContain('SENTINEL_API_KEY_DO_NOT_LEAK');
    expect(raw).not.toContain('SENTINEL_EMAIL_DO_NOT_LEAK@example.com');
    // no tmp file left behind
    const files = fs.readdirSync(dir);
    expect(files.filter((f) => f.includes('.tmp'))).toEqual([]);

    // status returns booleans/backend only
    const readBack = await backend.getStatus();
    expect(readBack.apiKeyPresent).toBe(true);
    expect(readBack.emailPresent).toBe(true);
    expect(readBack.backend).toBe('keychain');
    expect(JSON.stringify(readBack)).not.toContain('SENTINEL_API_KEY_DO_NOT_LEAK');

    // internal accessor works (main-only)
    const values = await backend.getSecretValues();
    expect(values.apiKey).toBe('SENTINEL_API_KEY_DO_NOT_LEAK');
  });

  it('clear removes file', async () => {
    const dir = makeTmp();
    const filePath = path.join(dir, 'secrets.bin');
    const safeStorage = {
      isEncryptionAvailable: () => true,
      encryptString: (plainText: string) => Buffer.from(plainText, 'utf8'),
      decryptString: (encrypted: Buffer) => encrypted.toString('utf8'),
    };
    const backend = createSafeStorageBackend({ filePath, safeStorage, backendKind: 'dpapi' });
    await backend.set({ apiKey: 'x-secret' });
    expect(fs.existsSync(filePath)).toBe(true);
    const cleared = await backend.clear();
    expect(fs.existsSync(filePath)).toBe(false);
    expect(cleared.apiKeyPresent).toBe(false);
    expect(cleared.emailPresent).toBe(false);
  });

  it('returns memory-only status when backend unavailable', async () => {
    const dir = makeTmp();
    const filePath = path.join(dir, 'secrets.bin');
    const safeStorage = {
      isEncryptionAvailable: () => false,
      encryptString: (plainText: string) => Buffer.from(plainText, 'utf8'),
      decryptString: (encrypted: Buffer) => encrypted.toString('utf8'),
    };
    const backend = createSafeStorageBackend({ filePath, safeStorage, backendKind: 'keychain' });
    const status = await backend.getStatus();
    expect(status.backend).toBe('memory-only');
    expect(status.persisted).toBe(false);
    await expect(backend.set({ apiKey: 'x' })).rejects.toThrow('SECRET_STORE_UNAVAILABLE');
  });
});

describe('redaction', () => {
  it('redacts known secret key names from text', () => {
    const out = redactSecrets('apiKey=SECRET-SENTINEL token=abc');
    expect(out).not.toContain('apiKey');
    expect(out).not.toContain('token');
    expect(out).toContain('[redacted]');
  });

  it('redacts configured secret values', () => {
    const out = redactSecretValues('hello SENTINEL_API_KEY_DO_NOT_LEAK world', ['SENTINEL_API_KEY_DO_NOT_LEAK']);
    expect(out).not.toContain('SENTINEL_API_KEY_DO_NOT_LEAK');
    expect(out).toContain('[REDACTED_SECRET]');
  });

  it('normalizes errors without leaking details', () => {
    const err = normalizeError(new Error('apiKey=SECRET-SENTINEL'), {
      stage: 'unknown',
      correlationId: 'req_12345678',
      code: 'INTERNAL_ERROR',
      details: { apiKey: 'SECRET-SENTINEL', safe: 'ok' },
    });
    expect(err.code).toBe('INTERNAL_ERROR');
    expect(err.correlationId).toBe('req_12345678');
    expect(err.message).not.toContain('apiKey');
    expect(JSON.stringify(err.details)).not.toContain('SECRET-SENTINEL');
    expect(JSON.stringify(err.details)).toContain('ok');
  });
});
