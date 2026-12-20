/** System handlers: app status, settings, secrets, diagnostics, parser and export. */
import * as fs from 'node:fs';
import * as path from 'node:path';
import { dialog } from 'electron';
import type { RouteTable } from '../ipc';
import { IPC_REQUEST_CHANNELS } from '../../shared/ipc';
import { LIMITS } from '../../shared/limits';
import type { NormalizedError } from '../../shared/errors';
import type { AppStatus, BinaryCandidate, DiagnosticsReport, SettingsUpdatePayload } from '../../shared/app';
import { applySettingsUpdate, defaultSettings, exportSettingsDocument, parseSettingsImport } from '../services/settingsService';
import { BINARY_TOOLS, discoverBinary, redactDisplayPath } from '../../core/discovery/binaryDiscovery';
import { parseEntrezText } from '../../core/parser/xml';
import type { ParsePayload, ParseResult } from '../../shared/parser';
import type { ExportPayload, ExportResult } from '../../shared/export';
import { redactSecretValues, redactSecretValuesDeep } from '../../core/redaction';
import { formatExportContent, sanitizeExportFilename } from '../../core/export/formatExport';
import type { HandlerContext } from './context';

export function registerSystem(routes: RouteTable, ctx: HandlerContext): void {
  const { deps, getWin, saveSettingsAndEmit, ensureHistoryLoaded, getSecretValuesSafe } = ctx;

  // --- app ---
  routes.set(IPC_REQUEST_CHANNELS.APP_STATUS, {
    channel: IPC_REQUEST_CHANNELS.APP_STATUS,
    schema: routes.get(IPC_REQUEST_CHANNELS.APP_STATUS)!.schema,
    handler: async () => {
      const status: AppStatus = {
        appVersion: '0.1.0',
        apiVersion: 1,
        schemaVersion: 1,
        platform: process.platform as AppStatus['platform'],
        resultCacheMaxEntries: LIMITS.RESULT_CACHE_MAX_ENTRIES,
        resultCacheMaxBytes: LIMITS.RESULT_CACHE_MAX_BYTES,
      };
      return status;
    },
  });

  // --- settings ---
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_GET, { channel: IPC_REQUEST_CHANNELS.SETTINGS_GET, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_GET)!.schema, handler: async () => deps.getSettings() });
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_UPDATE, { channel: IPC_REQUEST_CHANNELS.SETTINGS_UPDATE, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_UPDATE)!.schema, handler: async (payload, request) => { try { return await saveSettingsAndEmit(applySettingsUpdate(deps.getSettings(), payload as SettingsUpdatePayload)); } catch (e) { const msg = e instanceof Error ? e.message : 'Invalid settings'; throw Object.assign(new Error(msg), { normalized: { code: 'VALIDATION_ERROR', message: msg, stage: 'validation', retryable: false, correlationId: request.requestId } satisfies NormalizedError }); } } });
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_RESET, { channel: IPC_REQUEST_CHANNELS.SETTINGS_RESET, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_RESET)!.schema, handler: async () => saveSettingsAndEmit(defaultSettings()) });
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT, { channel: IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_EXPORT_DOCUMENT)!.schema, handler: async () => exportSettingsDocument(deps.getSettings()) });
  routes.set(IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT, { channel: IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT, schema: routes.get(IPC_REQUEST_CHANNELS.SETTINGS_IMPORT_DOCUMENT)!.schema, handler: async (payload, request) => { try { return await saveSettingsAndEmit(parseSettingsImport(payload)); } catch (e) { const msg = e instanceof Error ? e.message : 'Import failed'; const code = msg === 'SCHEMA_UNSUPPORTED' ? 'SCHEMA_UNSUPPORTED' : msg === 'IMPORT_INVALID' ? 'IMPORT_INVALID' : 'STORAGE_ERROR'; const stage = code === 'SCHEMA_UNSUPPORTED' || code === 'IMPORT_INVALID' ? 'validation' : 'storage'; throw Object.assign(new Error(msg), { normalized: { code, message: msg, stage, retryable: false, correlationId: request.requestId } satisfies NormalizedError }); } } });

  // --- secrets ---
  routes.set(IPC_REQUEST_CHANNELS.SECRETS_STATUS, { channel: IPC_REQUEST_CHANNELS.SECRETS_STATUS, schema: routes.get(IPC_REQUEST_CHANNELS.SECRETS_STATUS)!.schema, handler: async () => deps.secrets.getStatus() });
  routes.set(IPC_REQUEST_CHANNELS.SECRETS_SET, { channel: IPC_REQUEST_CHANNELS.SECRETS_SET, schema: routes.get(IPC_REQUEST_CHANNELS.SECRETS_SET)!.schema, handler: async (payload) => deps.secrets.set(payload as { apiKey?: string; email?: string }) });
  routes.set(IPC_REQUEST_CHANNELS.SECRETS_CLEAR, { channel: IPC_REQUEST_CHANNELS.SECRETS_CLEAR, schema: routes.get(IPC_REQUEST_CHANNELS.SECRETS_CLEAR)!.schema, handler: async () => deps.secrets.clear() });

  // --- diagnostics ---
  routes.set(IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN, {
    channel: IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN,
    schema: routes.get(IPC_REQUEST_CHANNELS.DIAGNOSTICS_RUN)!.schema,
    handler: async () => {
      const settings = deps.getSettings();
      const binaries: BinaryCandidate[] = [];
      const issues: DiagnosticsReport['issues'] = [];
      const home = process.env.HOME ?? process.env.USERPROFILE ?? '';
      for (const tool of BINARY_TOOLS) {
        const outcome = discoverBinary(tool, {
          settings: { binaryPath: settings.binaryPath, binaryDirectory: settings.binaryDirectory, allowWindowsScriptWrappers: settings.allowWindowsScriptWrappers },
          env: { platform: process.platform as 'win32' | 'darwin' | 'linux', edirectHome: process.env.EDIRECT_HOME, pathEntries: (process.env.PATH ?? '').split(path.delimiter).filter(Boolean) },
          fs: { existsSync: (p: string) => fs.existsSync(p), statSync: (p: string) => { try { return fs.statSync(p); } catch { return null; } } },
        });
        if (outcome.resolved) {
          binaries.push({ ...outcome.resolved, path: redactDisplayPath(outcome.resolved.path, home) });
        } else {
          for (const c of outcome.candidates) binaries.push({ ...c, path: redactDisplayPath(c.path, home) });
          if (outcome.error) {
            issues.push({ code: (outcome.error.code as NormalizedError['code']), message: `${tool}: ${outcome.error.message}`, hint: 'Configure binary path or directory in Settings.' });
          }
        }
      }
      const report: DiagnosticsReport = {
        platform: process.platform as DiagnosticsReport['platform'],
        edirectHomeDisplay: process.env.EDIRECT_HOME ? redactDisplayPath(process.env.EDIRECT_HOME, home) : null,
        pathDirectoryCount: (process.env.PATH ?? '').split(path.delimiter).filter(Boolean).length,
        secrets: await deps.secrets.getStatus(),
        binaries,
        issues,
      };
      return report;
    },
  });

  // --- parser ---
  routes.set(IPC_REQUEST_CHANNELS.PARSER_PARSE, {
    channel: IPC_REQUEST_CHANNELS.PARSER_PARSE,
    schema: routes.get(IPC_REQUEST_CHANNELS.PARSER_PARSE)!.schema,
    handler: async (payload, request) => {
      const p = payload as ParsePayload;
      const settings = deps.getSettings();
      const output = parseEntrezText(p.text, p.hint, p.maxRows ?? settings.maxRows);
      const result: ParseResult = { requestId: request.requestId, warnings: output.warnings, output };
      return result;
    },
  });

  // --- export ---
  routes.set(IPC_REQUEST_CHANNELS.EXPORT_SAVE, {
    channel: IPC_REQUEST_CHANNELS.EXPORT_SAVE,
    schema: routes.get(IPC_REQUEST_CHANNELS.EXPORT_SAVE)!.schema,
    handler: async (payload, request) => {
      const p = payload as ExportPayload;
      let content = '';
      if (p.source.kind === 'result') {
        const cached = deps.resultCache.get(p.source.resultId);
        if (!cached) {
          throw Object.assign(new Error('Result not found'), { normalized: { code: 'NOT_FOUND', message: 'Result not found in cache', stage: 'export', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
        }
        const secretValues = await getSecretValuesSafe();
        content = formatExportContent({
          stdout: redactSecretValues(cached.stdout, secretValues),
          stderr: redactSecretValues(cached.stderr, secretValues),
          structured: redactSecretValuesDeep(cached.structured, secretValues),
          format: p.format,
          includeStderr: p.includeStderr === true,
        });
      } else {
        await ensureHistoryLoaded();
        const raw = await deps.historyStore.getRaw(p.source.historyId);
        if (!raw) {
          throw Object.assign(new Error('History raw not found'), { normalized: { code: 'NOT_FOUND', message: 'History raw snapshot not found', stage: 'export', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
        }
        const secretValues = await getSecretValuesSafe();
        content = formatExportContent({
          stdout: redactSecretValues(raw.raw.stdout, secretValues),
          stderr: redactSecretValues(raw.raw.stderr, secretValues),
          structured: undefined,
          format: p.format,
          includeStderr: p.includeStderr === true,
        });
      }

      const base = sanitizeExportFilename(p.defaultFilename);
      const defaultPath = `${base}.${p.format}`;
      const win2 = getWin();
      const res = win2
        ? await dialog.showSaveDialog(win2, { defaultPath, filters: [{ name: p.format.toUpperCase(), extensions: [p.format] }] })
        : await dialog.showSaveDialog({ defaultPath, filters: [{ name: p.format.toUpperCase(), extensions: [p.format] }] });
      if (res.canceled || !res.filePath) {
        throw Object.assign(new Error('Export cancelled'), { normalized: { code: 'EXPORT_CANCELLED', message: 'Export cancelled', stage: 'export', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
      }
      const target = res.filePath;
      if (!path.isAbsolute(target)) {
        throw Object.assign(new Error('Invalid export path'), { normalized: { code: 'VALIDATION_ERROR', message: 'Export path must be absolute', stage: 'export', retryable: false, correlationId: request.requestId } satisfies NormalizedError });
      }
      await fs.promises.writeFile(target, content, 'utf8');
      const bytesWritten = Buffer.byteLength(content, 'utf8');
      return { requestId: request.requestId, warnings: [], path: target, bytesWritten, cancelled: false } satisfies ExportResult;
    },
  });
}
