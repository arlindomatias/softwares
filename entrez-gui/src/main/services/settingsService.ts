// src/main/services/settingsService.ts
// Settings load/update/reset/export/import with versioned schema and
// atomic writes (temp file + rename).

import * as fs from 'node:fs';
import * as path from 'node:path';
import {
  SettingsFileV1Schema,
  SettingsUpdatePayloadSchema,
  SettingsImportPayloadSchema,
} from '../../shared/schemas';
import type { AppSettings, SettingsUpdatePayload } from '../../shared/app';
import type { SettingsFileV1 } from '../../shared/persistence';
import type { SettingsExportDocumentV1 } from '../../shared/export';
import { LIMITS } from '../../shared/limits';

export function defaultSettings(): AppSettings {
  return {
    schemaVersion: 1,
    binaryPath: null,
    binaryDirectory: null,
    allowWindowsScriptWrappers: true,
    timeoutMs: LIMITS.DEFAULT_TIMEOUT_MS,
    stdoutLimitBytes: LIMITS.DEFAULT_STDOUT_LIMIT_BYTES,
    stderrLimitBytes: LIMITS.DEFAULT_STDERR_LIMIT_BYTES,
    maxRows: LIMITS.DEFAULT_MAX_ROWS,
    defaultFetchFormat: 'xml',
    theme: 'system',
    locale: 'en',
  };
}

export function loadSettingsFile(raw: string): SettingsFileV1 {
  if (raw.length > LIMITS.MAX_SETTINGS_FILE_BYTES) {
    throw new Error('settings file too large');
  }
  const json = JSON.parse(raw) as unknown;
  const parsed = SettingsFileV1Schema.safeParse(json);
  if (parsed.success) {
    return parsed.data as SettingsFileV1;
  }

  // Migration path: accept legacy v0 shape and migrate to v1.
  const obj = json && typeof json === 'object' ? (json as Record<string, unknown>) : null;
  const version = obj && typeof obj.schemaVersion === 'number' ? obj.schemaVersion : undefined;
  if (version === 0) {
    const legacySettings = (obj?.settings && typeof obj.settings === 'object') ? (obj.settings as Record<string, unknown>) : {};
    const migrated: SettingsFileV1 = {
      schemaVersion: 1,
      settings: {
        ...defaultSettings(),
        ...(typeof legacySettings.binaryPath === 'string' || legacySettings.binaryPath === null ? { binaryPath: legacySettings.binaryPath as string | null } : {}),
        ...(typeof legacySettings.binaryDirectory === 'string' || legacySettings.binaryDirectory === null ? { binaryDirectory: legacySettings.binaryDirectory as string | null } : {}),
        ...(typeof legacySettings.allowWindowsScriptWrappers === 'boolean' ? { allowWindowsScriptWrappers: legacySettings.allowWindowsScriptWrappers } : {}),
        ...(typeof legacySettings.timeoutMs === 'number' ? { timeoutMs: legacySettings.timeoutMs } : {}),
        ...(typeof legacySettings.stdoutLimitBytes === 'number' ? { stdoutLimitBytes: legacySettings.stdoutLimitBytes } : {}),
        ...(typeof legacySettings.stderrLimitBytes === 'number' ? { stderrLimitBytes: legacySettings.stderrLimitBytes } : {}),
        ...(typeof legacySettings.maxRows === 'number' ? { maxRows: legacySettings.maxRows } : {}),
        ...(legacySettings.defaultFetchFormat === 'abstract' || legacySettings.defaultFetchFormat === 'apa' || legacySettings.defaultFetchFormat === 'docsum' || legacySettings.defaultFetchFormat === 'fasta' || legacySettings.defaultFetchFormat === 'gb' || legacySettings.defaultFetchFormat === 'gbc' || legacySettings.defaultFetchFormat === 'medline' || legacySettings.defaultFetchFormat === 'native' || legacySettings.defaultFetchFormat === 'pubmed' || legacySettings.defaultFetchFormat === 'text' || legacySettings.defaultFetchFormat === 'xml' ? { defaultFetchFormat: legacySettings.defaultFetchFormat } : {}),
        ...(legacySettings.theme === 'system' || legacySettings.theme === 'light' || legacySettings.theme === 'dark' ? { theme: legacySettings.theme } : {}),
        schemaVersion: 1,
        locale: 'en',
      },
      updatedAt: new Date().toISOString(),
    };
    const revalidated = SettingsFileV1Schema.safeParse(migrated);
    if (!revalidated.success) throw new Error('settings file failed schema validation');
    return revalidated.data as SettingsFileV1;
  }

  if (typeof version === 'number' && version > 1) {
    throw new Error('SCHEMA_UNSUPPORTED');
  }

  throw new Error('settings file failed schema validation');
}

export async function readSettingsFile(filePath: string): Promise<SettingsFileV1 | null> {
  try {
    const raw = await fs.promises.readFile(filePath, 'utf8');
    if (raw.length > LIMITS.MAX_SETTINGS_FILE_BYTES) {
      throw new Error('settings file too large');
    }
    return loadSettingsFile(raw);
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === 'ENOENT') return null;
    throw e;
  }
}

export async function writeSettingsFileAtomically(filePath: string, data: SettingsFileV1): Promise<void> {
  const dir = path.dirname(filePath);
  await fs.promises.mkdir(dir, { recursive: true });
  const tmp = path.join(dir, `.${path.basename(filePath)}.${process.pid}.tmp`);
  await fs.promises.writeFile(tmp, JSON.stringify(data), { mode: 0o600 });
  await fs.promises.rename(tmp, filePath);
}

export async function saveSettings(filePath: string, settings: AppSettings): Promise<SettingsFileV1> {
  const data: SettingsFileV1 = {
    schemaVersion: 1,
    settings,
    updatedAt: new Date().toISOString(),
  };
  await writeSettingsFileAtomically(filePath, data);
  return data;
}

export function applySettingsUpdate(current: AppSettings, update: SettingsUpdatePayload): AppSettings {
  // SchemaVersion and locale are not client-writable.
  const parsed = SettingsUpdatePayloadSchema.safeParse(update);
  if (!parsed.success) {
    throw new Error('invalid settings update');
  }
  const next: AppSettings = {
    ...current,
    ...parsed.data,
    schemaVersion: 1,
    locale: 'en',
  };
  return next;
}

export async function exportSettingsDocument(settings: AppSettings): Promise<SettingsExportDocumentV1> {
  return {
    kind: 'entrez-gui-settings',
    schemaVersion: 1,
    exportedAt: new Date().toISOString(),
    settings,
  };
}

export function parseSettingsImport(raw: unknown): SettingsFileV1['settings'] {
  const parsed = SettingsImportPayloadSchema.safeParse(raw);
  if (!parsed.success) {
    const hasVersion = typeof (raw as { document?: { schemaVersion?: unknown } })?.document?.schemaVersion === 'number'
      && (raw as { document: { schemaVersion: number } }).document.schemaVersion !== 1;
    if (hasVersion) {
      throw new Error('SCHEMA_UNSUPPORTED');
    }
    throw new Error('IMPORT_INVALID');
  }
  return parsed.data.document.settings;
}
