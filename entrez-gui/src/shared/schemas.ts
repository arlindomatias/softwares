// src/shared/schemas.ts
// Runtime Zod schemas for the shared contract types.
// All schemas are strict: unknown keys are rejected. This file is the only
// runtime validator for IPC payloads; the TypeScript interfaces in the
// contract modules are the compile-time source of truth.

import { z } from 'zod';
import { LIMITS, PATTERNS } from './limits';

/* ---------- generic helpers ---------- */

const strictObject = <T extends z.ZodRawShape>(shape: T) => z.object(shape).strict();

const requestIdSchema = z.string().regex(new RegExp(PATTERNS.REQUEST_ID));
const dbSchema = z.string().regex(new RegExp(PATTERNS.DATABASE));
const uidSchema = z.string().regex(new RegExp(PATTERNS.UID));
const isoDateTimeSchema = z.string().regex(new RegExp(PATTERNS.ISO_DATE_TIME));
const historyRawRefSchema = z.string().regex(new RegExp(PATTERNS.HISTORY_RAW_REF));

const noControl = (value: string): boolean => {
  for (let i = 0; i < value.length; i += 1) {
    const code = value.charCodeAt(i);
    if (code <= 0x1f || code === 0x7f) return false;
  }
  return true;
};

const printableNoControl = (max: number) =>
  z.string().min(1).max(max).refine(noControl, 'no control characters');

const intBetween = (min: number, max: number) => z.number().int().min(min).max(max);

const optInt = (min: number, max: number) => intBetween(min, max).optional();

const optStringRe = (pattern: RegExp) => z.string().regex(pattern).optional();

export const emptyPayloadSchema = strictObject({});

/* ---------- envelope ---------- */

export const IpcRequestEnvelopeSchema = strictObject({
  apiVersion: z.literal(1),
  requestId: requestIdSchema,
  payload: z.unknown(),
});

export const EmptyPayloadEnvelope = emptyPayloadSchema;

/* ---------- shared payload schemas ---------- */

export const SearchPayloadSchema = strictObject({
  db: dbSchema,
  term: z.string().min(1).max(LIMITS.MAX_TERM_CHARS).refine(noControl, 'term has control characters'),
  retmax: optInt(1, 10_000),
  retstart: optInt(0, 999_999),
  sort: z
    .enum(['relevance', 'pub date', 'Author', 'Journal', 'Title', 'Volume', 'default'])
    .optional(),
  datetype: z.enum(['pdat', 'edat', 'mdat']).optional(),
  mindate: optStringRe(new RegExp(PATTERNS.EDIRECT_DATE)),
  maxdate: optStringRe(new RegExp(PATTERNS.EDIRECT_DATE)),
  useHistory: z.boolean().optional(),
  webEnv: z.string().min(1).max(512).refine(noControl, 'webEnv has control characters').optional(),
  queryKey: intBetween(1, 999_999).optional(),
  timeoutMs: optInt(LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS),
  stdoutLimitBytes: optInt(LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES),
  stderrLimitBytes: optInt(LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES),
});

const requireIdsOrHistory = (ctx: z.RefinementCtx, data: Record<string, unknown>): void => {
  const ids = data.ids;
  const hasIds = Array.isArray(ids) && ids.length > 0;
  const hasHistory = typeof data.webEnv === 'string' && data.webEnv.length > 0 && Number.isInteger(data.queryKey);
  if (!hasIds && !hasHistory) {
    ctx.addIssue({
      code: z.ZodIssueCode.custom,
      path: ['ids'],
      message: 'ids or webEnv+queryKey required',
    });
  }
};

const idsSchema = z.array(uidSchema).min(1).max(LIMITS.MAX_IDS);

export const SummaryPayloadSchema = strictObject({
  db: dbSchema,
  ids: idsSchema.optional(),
  webEnv: z.string().min(1).max(512).refine(noControl, 'webEnv has control characters').optional(),
  queryKey: intBetween(1, 999_999).optional(),
  retmax: optInt(1, 10_000),
  retstart: optInt(0, 999_999),
  timeoutMs: optInt(LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS),
  stdoutLimitBytes: optInt(LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES),
  stderrLimitBytes: optInt(LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES),
}).superRefine((data, ctx) => {
  requireIdsOrHistory(ctx, data as unknown as Record<string, unknown>);
});

const fetchFormatSchema = z.enum([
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
]);

export const FetchPayloadSchema = strictObject({
  db: dbSchema,
  ids: idsSchema.optional(),
  webEnv: z.string().min(1).max(512).refine(noControl, 'webEnv has control characters').optional(),
  queryKey: intBetween(1, 999_999).optional(),
  format: fetchFormatSchema,
  retmax: optInt(1, 10_000),
  retstart: optInt(0, 999_999),
  timeoutMs: optInt(LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS),
  stdoutLimitBytes: optInt(LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES),
  stderrLimitBytes: optInt(LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES),
}).superRefine((data, ctx) => {
  requireIdsOrHistory(ctx, data as unknown as Record<string, unknown>);
});

export const LinksPayloadSchema = strictObject({
  db: dbSchema,
  mode: z.enum(['neighbors', 'target', 'cited', 'cites', 'available']),
  ids: idsSchema.optional(),
  webEnv: z.string().min(1).max(512).refine(noControl, 'webEnv has control characters').optional(),
  queryKey: intBetween(1, 999_999).optional(),
  targetDb: dbSchema.optional(),
  timeoutMs: optInt(LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS),
  stdoutLimitBytes: optInt(LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES),
  stderrLimitBytes: optInt(LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES),
}).superRefine((data, ctx) => {
  if (data.mode !== 'available') {
    requireIdsOrHistory(ctx, data as unknown as Record<string, unknown>);
  }
  if (data.mode === 'target' && typeof data.targetDb !== 'string') {
    ctx.addIssue({
      code: z.ZodIssueCode.custom,
      path: ['targetDb'],
      message: 'targetDb required when mode=target',
    });
  }
});

export const EpostPayloadSchema = strictObject({
  db: dbSchema,
  ids: z.array(uidSchema).min(1).max(LIMITS.MAX_IDS),
  label: z.string().min(1).max(120).refine(noControl, 'label has control characters').optional(),
  timeoutMs: optInt(LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS),
  stdoutLimitBytes: optInt(LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES),
  stderrLimitBytes: optInt(LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES),
});

/* ---------- settings / secrets / diagnostics ---------- */

const pathOrNullSchema = z.string().max(1024).refine((v) => !v.includes('\0'), 'no NUL').nullable();

export const SettingsUpdatePayloadSchema = strictObject({
  binaryPath: pathOrNullSchema.optional(),
  binaryDirectory: pathOrNullSchema.optional(),
  allowWindowsScriptWrappers: z.boolean().optional(),
  timeoutMs: optInt(LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS),
  stdoutLimitBytes: optInt(LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES),
  stderrLimitBytes: optInt(LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES),
  maxRows: optInt(LIMITS.MIN_MAX_ROWS, LIMITS.MAX_MAX_ROWS),
  defaultFetchFormat: fetchFormatSchema.optional(),
  theme: z.enum(['system', 'light', 'dark']).optional(),
});

export const SecretsSetPayloadSchema = strictObject({
  apiKey: printableNoControl(256).optional(),
  email: printableNoControl(254).optional(),
});

const AppSettingsSchema = strictObject({
  schemaVersion: z.literal(1),
  binaryPath: pathOrNullSchema,
  binaryDirectory: pathOrNullSchema,
  allowWindowsScriptWrappers: z.boolean(),
  timeoutMs: intBetween(LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS),
  stdoutLimitBytes: intBetween(LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES),
  stderrLimitBytes: intBetween(LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES),
  maxRows: intBetween(LIMITS.MIN_MAX_ROWS, LIMITS.MAX_MAX_ROWS),
  defaultFetchFormat: fetchFormatSchema,
  theme: z.enum(['system', 'light', 'dark']),
  locale: z.literal('en'),
});

export const SettingsExportDocumentV1Schema = strictObject({
  kind: z.literal('entrez-gui-settings'),
  schemaVersion: z.literal(1),
  exportedAt: isoDateTimeSchema,
  settings: AppSettingsSchema,
});

export const SettingsImportPayloadSchema = strictObject({
  document: SettingsExportDocumentV1Schema,
});

/* ---------- free command ---------- */

const freeTextSchema = z
  .string()
  .min(1)
  .max(LIMITS.MAX_FREE_COMMAND_CHARS)
  .refine((v) => !/[\n\r\0]/.test(v), 'free command must not contain newline, carriage return, or NUL');

export const FreeCommandPreviewPayloadSchema = strictObject({
  text: freeTextSchema,
});

export const FreeCommandRunPayloadSchema = strictObject({
  text: freeTextSchema,
  dryRun: z.boolean().optional(),
  timeoutMs: optInt(LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS),
  stdoutLimitBytes: optInt(LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES),
  stderrLimitBytes: optInt(LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES),
});

/* ---------- parser ---------- */

export const ParsePayloadSchema = strictObject({
  text: z.string().min(1).max(LIMITS.MAX_IPC_REQUEST_BYTES),
  hint: z
    .enum([
      'esearch',
      'esummary',
      'efetch-pubmed',
      'efetch-docsum',
      'efetch-insdseq',
      'efetch-taxonomy',
      'elink',
      'elinks',
      'einfo',
      'epost',
      'generic-xml',
      'fasta',
      'genbank',
      'text',
    ])
    .optional(),
  maxRows: optInt(LIMITS.MIN_MAX_ROWS, LIMITS.MAX_MAX_ROWS),
});

/* ---------- history ---------- */

const safeValueSchema: z.ZodType<unknown> = z.lazy(() =>
  z.union([
    z.string(),
    z.number(),
    z.boolean(),
    z.null(),
    z.array(safeValueSchema),
    z.record(z.string(), safeValueSchema),
  ]),
);

export const HistoryRequestSnapshotSchema = strictObject({
  operation: z.enum(['search', 'summary', 'fetch', 'links', 'epost', 'free']),
  db: dbSchema,
  summary: z.string().min(1).max(512).refine(noControl, 'summary has control characters'),
  params: z.record(z.string(), safeValueSchema).refine((v) => Object.keys(v).length <= 32, 'params too many keys'),
});

export const HistorySummarySchema = strictObject({
  count: z.number().int().min(0),
  idsPreview: z.array(uidSchema).max(20),
  format: fetchFormatSchema.optional(),
  truncated: z.boolean(),
});

const HistoryEntryBaseShape = {
  id: requestIdSchema,
  label: z.string().min(1).max(120).refine(noControl, 'label has control characters'),
  db: dbSchema,
  createdAt: isoDateTimeSchema,
  lastUsedAt: isoDateTimeSchema,
};

export const NcbiHistoryEntrySchema = strictObject({
  ...HistoryEntryBaseShape,
  kind: z.literal('ncbi'),
  webEnv: z.string().min(1).max(512).refine(noControl, 'webEnv has control characters'),
  queryKey: intBetween(1, 999_999),
  count: z.number().int().min(0),
  query: z.string().max(LIMITS.MAX_TERM_CHARS).optional(),
});

export const LocalHistoryEntrySchema = strictObject({
  ...HistoryEntryBaseShape,
  kind: z.literal('local'),
  operation: z.enum(['search', 'summary', 'fetch', 'links', 'epost', 'free']),
  request: HistoryRequestSnapshotSchema,
  summary: HistorySummarySchema,
  rawRef: historyRawRefSchema.optional(),
});

const NewLocalHistoryEntrySchema = strictObject({
  kind: z.literal('local'),
  operation: z.enum(['search', 'summary', 'fetch', 'links', 'epost', 'free']),
  label: z.string().min(1).max(120).refine(noControl, 'label has control characters'),
  db: dbSchema,
  request: HistoryRequestSnapshotSchema,
  summary: HistorySummarySchema,
  rawSnapshot: z.string().max(LIMITS.MAX_RAW_SNAPSHOT_BYTES).optional(),
});

export const HistorySavePayloadSchema = strictObject({
  entry: NewLocalHistoryEntrySchema,
});

export const HistoryIdPayloadSchema = strictObject({
  historyId: requestIdSchema,
});

export const HistoryDeletePayloadSchema = HistoryIdPayloadSchema;
export const HistoryTouchPayloadSchema = HistoryIdPayloadSchema;
export const HistoryGetRawPayloadSchema = HistoryIdPayloadSchema;

export const HistoryExportDocumentV1Schema = strictObject({
  kind: z.literal('entrez-gui-history'),
  schemaVersion: z.literal(1),
  exportedAt: isoDateTimeSchema,
  entries: z.array(LocalHistoryEntrySchema).max(LIMITS.MAX_HISTORY_ENTRIES),
});

export const HistoryImportPayloadSchema = strictObject({
  document: HistoryExportDocumentV1Schema,
  mode: z.enum(['merge', 'replace']),
});

/* ---------- export ---------- */

export const ExportSourceSchema = z.union([
  strictObject({ kind: z.literal('result'), resultId: requestIdSchema }),
  strictObject({ kind: z.literal('history'), historyId: requestIdSchema }),
]);

export const ExportPayloadSchema = strictObject({
  source: ExportSourceSchema,
  format: z.enum(['txt', 'xml', 'csv', 'tsv', 'json']),
  defaultFilename: z.string().min(1).max(120),
  includeStderr: z.boolean().optional(),
});

/* ---------- command cancel ---------- */

export const CommandCancelPayloadSchema = strictObject({
  targetRequestId: requestIdSchema,
});

/* ---------- persistence records ---------- */

export const SettingsFileV1Schema = strictObject({
  schemaVersion: z.literal(1),
  settings: AppSettingsSchema,
  updatedAt: isoDateTimeSchema,
});

export const HistoryIndexV1Schema = strictObject({
  schemaVersion: z.literal(1),
  entries: z.array(z.union([NcbiHistoryEntrySchema, LocalHistoryEntrySchema])).max(LIMITS.MAX_HISTORY_ENTRIES),
  updatedAt: isoDateTimeSchema,
});
