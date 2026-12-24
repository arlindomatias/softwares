// src/shared/persistence.ts
// Persistence record contracts (docs/contracts.md section 10).

import type { AppSettings } from './app';
import type { HistoryEntry } from './history';

export interface SettingsFileV1 {
  schemaVersion: 1;
  settings: AppSettings;
  updatedAt: string;
}

export interface SecretPlaintextV1 {
  schemaVersion: 1;
  apiKey?: string;
  email?: string;
}

export interface SecretsFileV1 {
  schemaVersion: 1;
  encryption: 'electron-safeStorage-v1';
  ciphertextBase64: string; // encryptStringAsync(SecretPlaintextV1)
  updatedAt: string;
}

export interface HistoryIndexV1 {
  schemaVersion: 1;
  entries: HistoryEntry[];
  updatedAt: string;
}
