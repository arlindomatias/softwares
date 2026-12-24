// src/main/services/secretsService.ts
// Secret storage via Electron safeStorage, with a memory-only fallback
// (ADR-004). Never returns secret values.

import * as fs from 'node:fs';
import * as path from 'node:path';
import type { SecretStatus, SecretStorageBackend } from '../../shared/app';
import type { SecretPlaintextV1, SecretsFileV1 } from '../../shared/persistence';

export interface SecretValues {
  apiKey?: string;
  email?: string;
}

export interface SecretsBackend {
  readonly kind: SecretStorageBackend;
  readonly persisted: boolean;
  isEncryptionAvailable(): Promise<boolean>;
  getStatus(): Promise<SecretStatus>;
  set(values: { apiKey?: string; email?: string }): Promise<SecretStatus>;
  clear(): Promise<SecretStatus>;
  /**
   * Main-only internal accessor. Never expose over IPC/preload.
   * Returns decrypted values for child-process env injection and redaction.
   */
  getSecretValues(): Promise<SecretValues>;
}

const defaultStatus = (backend: SecretStorageBackend, persisted: boolean): SecretStatus => ({
  apiKeyPresent: false,
  emailPresent: false,
  backend,
  persisted,
});

const platformBackend = (): SecretStorageBackend => {
  if (process.platform === 'darwin') return 'keychain';
  if (process.platform === 'win32') return 'dpapi';
  if (process.platform === 'linux') return 'unknown';
  return 'unknown';
};

export function createMemorySecretsBackend(): SecretsBackend {
  let data: SecretPlaintextV1 = { schemaVersion: 1 };
  const status = (): SecretStatus => ({
    apiKeyPresent: typeof data.apiKey === 'string' && data.apiKey.length > 0,
    emailPresent: typeof data.email === 'string' && data.email.length > 0,
    backend: 'memory-only',
    persisted: false,
  });
  return {
    kind: 'memory-only',
    persisted: false,
    async isEncryptionAvailable() {
      return false;
    },
    async getStatus() {
      return status();
    },
    async set(values) {
      data = {
        schemaVersion: 1,
        apiKey: values.apiKey !== undefined ? values.apiKey : data.apiKey,
        email: values.email !== undefined ? values.email : data.email,
      };
      return status();
    },
    async clear() {
      data = { schemaVersion: 1 };
      return status();
    },
    async getSecretValues() {
      return {
        ...(data.apiKey ? { apiKey: data.apiKey } : {}),
        ...(data.email ? { email: data.email } : {}),
      };
    },
  };
}

export interface ElectronSafeStorageLike {
  isEncryptionAvailable(): boolean;
  encryptString(plainText: string): Buffer;
  decryptString(encrypted: Buffer): string;
}

export function createSafeStorageBackend(options: {
  filePath: string;
  safeStorage: ElectronSafeStorageLike;
  backendKind?: SecretStorageBackend;
}): SecretsBackend {
  const { filePath, safeStorage } = options;
  const backendKind = options.backendKind ?? platformBackend();

  const readPlaintext = async (): Promise<SecretPlaintextV1> => {
    try {
      const raw = await fs.promises.readFile(filePath, 'utf8');
      const parsed = JSON.parse(raw) as SecretsFileV1;
      if (parsed.schemaVersion !== 1 || parsed.encryption !== 'electron-safeStorage-v1') {
        return { schemaVersion: 1 };
      }
      const buf = Buffer.from(parsed.ciphertextBase64, 'base64');
      const decrypted = safeStorage.decryptString(buf);
      const plain = JSON.parse(decrypted) as SecretPlaintextV1;
      if (plain.schemaVersion !== 1) return { schemaVersion: 1 };
      return plain;
    } catch {
      return { schemaVersion: 1 };
    }
  };

  const writePlaintext = async (plain: SecretPlaintextV1): Promise<void> => {
    const encrypted = safeStorage.encryptString(JSON.stringify(plain));
    const file: SecretsFileV1 = {
      schemaVersion: 1,
      encryption: 'electron-safeStorage-v1',
      ciphertextBase64: encrypted.toString('base64'),
      updatedAt: new Date().toISOString(),
    };
    const dir = path.dirname(filePath);
    await fs.promises.mkdir(dir, { recursive: true });
    const tmp = path.join(dir, `.${path.basename(filePath)}.${process.pid}.tmp`);
    await fs.promises.writeFile(tmp, JSON.stringify(file), { mode: 0o600 });
    await fs.promises.rename(tmp, filePath);
  };

  const statusFromPlain = (plain: SecretPlaintextV1): SecretStatus => ({
    apiKeyPresent: typeof plain.apiKey === 'string' && plain.apiKey.length > 0,
    emailPresent: typeof plain.email === 'string' && plain.email.length > 0,
    backend: backendKind,
    persisted: true,
  });

  return {
    kind: backendKind,
    persisted: true,
    async isEncryptionAvailable() {
      return safeStorage.isEncryptionAvailable();
    },
    async getStatus() {
      if (!safeStorage.isEncryptionAvailable()) return defaultStatus('memory-only', false);
      const plain = await readPlaintext();
      return statusFromPlain(plain);
    },
    async set(values) {
      if (!safeStorage.isEncryptionAvailable()) {
        throw new Error('SECRET_STORE_UNAVAILABLE');
      }
      const current = await readPlaintext();
      const next: SecretPlaintextV1 = {
        schemaVersion: 1,
        apiKey: values.apiKey !== undefined ? values.apiKey : current.apiKey,
        email: values.email !== undefined ? values.email : current.email,
      };
      await writePlaintext(next);
      return statusFromPlain(next);
    },
    async clear() {
      try {
        await fs.promises.unlink(filePath);
      } catch {
        // ignore missing file
      }
      return defaultStatus(backendKind, true);
    },
    async getSecretValues() {
      if (!safeStorage.isEncryptionAvailable()) return {};
      const plain = await readPlaintext();
      return {
        ...(plain.apiKey ? { apiKey: plain.apiKey } : {}),
        ...(plain.email ? { email: plain.email } : {}),
      };
    },
  };
}

export async function getSecretStatus(backend: SecretsBackend): Promise<SecretStatus> {
  return backend.getStatus();
}
