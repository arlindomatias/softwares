// src/renderer/views/FetchView.tsx
// Fetch (efetch) view: database plus explicit IDs or NCBI history session,
// format selector, structured/raw output toggles, copy, and export.

import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { FetchPayload, FetchResult } from '../../shared/domain';
import type { FetchFormat } from '../../shared/app';
import type { SafeValue } from '../../shared/errors';
import { FetchPayloadSchema } from '../../shared/schemas';
import { DATABASE_HINTS } from '../lib/databases';
import { fetchCountText, truncationWarnings } from '../lib/format';
import { checkDb, checkInt, firstSchemaIssue, normalizeDb, toInt } from '../lib/validation';
import { useCommandRun } from '../hooks/useCommandRun';
import { useIdsOrHistoryForm } from '../hooks/useIdsOrHistoryForm';
import { useUiStore } from '../stores/uiStore';
import { useSettingsStore } from '../stores/settingsStore';
import { ErrorBanner } from '../components/ErrorBanner';
import { WarningsList } from '../components/WarningsList';
import { LoadingBlock } from '../components/LoadingBlock';
import { EmptyState } from '../components/EmptyState';
import { CommandMeta } from '../components/CommandMeta';
import { ParserOutputPanel } from '../components/ParserOutputPanel';
import { RawOutputDetails } from '../components/RawOutputDetails';
import { ExportControls } from '../components/ExportControls';
import { IdsOrHistoryFields } from '../components/IdsOrHistoryFields';

const FETCH_FORMATS: readonly FetchFormat[] = [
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
];

function unionColumns(rows: Array<Record<string, SafeValue>>): string[] {
  const keys = new Set<string>();
  for (const row of rows) {
    for (const key of Object.keys(row)) keys.add(key);
  }
  return Array.from(keys);
}

export function FetchView(): JSX.Element {
  const activeView = useUiStore((s) => s.activeView);
  const draft = useUiStore((s) => s.draft);
  const consumeDraft = useUiStore((s) => s.consumeDraft);
  const defaultFormat = useSettingsStore((s) => s.settings?.defaultFetchFormat);
  const source = useIdsOrHistoryForm('fetch');

  const [db, setDb] = useState('pubmed');
  const [dbTouched, setDbTouched] = useState(false);
  const [format, setFormat] = useState<FetchFormat>('xml');
  const [formatTouched, setFormatTouched] = useState(false);
  const [retmax, setRetmax] = useState('20');
  const [retstart, setRetstart] = useState('0');
  const [rangeTouched, setRangeTouched] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const run = useCommandRun<FetchPayload, FetchResult>(window.entrezGui.fetch.run);
  const lastPayloadRef = useRef<FetchPayload | null>(null);

  // Adopt the configured default format until the user picks one manually.
  useEffect(() => {
    if (defaultFormat && !formatTouched) setFormat(defaultFormat);
  }, [defaultFormat, formatTouched]);

  const dbCheck = checkDb(db);
  const retmaxCheck = checkInt(retmax, 1, 10_000, 'Result count');
  const retstartCheck = checkInt(retstart, 0, 999_999, 'Start offset');
  const valid = dbCheck.ok && retmaxCheck.ok && retstartCheck.ok && source.sourceValid;

  // Recall a draft (history replay or follow-up from search/summary/links).
  useEffect(() => {
    if (!draft || activeView !== 'fetch') return;
    if (draft.db) setDb(draft.db);
    consumeDraft();
  }, [draft, activeView, consumeDraft]);

  const data = run.data;

  const noRecords = data !== null && data.records.length === 0;
  const countText = data === null ? null : noRecords ? '0 records' : fetchCountText(data);

  const fallbackTable = useMemo(() => {
    if (!data || data.records.length === 0) return null;
    return { columns: unionColumns(data.records), rows: data.records };
  }, [data]);

  function buildPayload(): FetchPayload | null {
    if (!valid) return null;
    const resolved = source.resolve();
    if (!resolved) return null;
    const payload: FetchPayload = { db: normalizeDb(db), format, ...resolved };
    const retmaxValue = toInt(retmax);
    const retstartValue = toInt(retstart);
    if (retmaxValue !== undefined) payload.retmax = retmaxValue;
    if (retstartValue !== undefined) payload.retstart = retstartValue;
    const parsed = FetchPayloadSchema.safeParse(payload);
    if (!parsed.success) {
      setFormError(firstSchemaIssue(parsed.error));
      return null;
    }
    setFormError(null);
    return parsed.data;
  }

  function onSubmit(event: FormEvent): void {
    event.preventDefault();
    setDbTouched(true);
    setRangeTouched(true);
    source.markIdsTouched();
    source.markHistoryTouched();
    const payload = buildPayload();
    if (!payload) return;
    lastPayloadRef.current = payload;
    void run.execute(payload);
  }

  function retry(): void {
    if (lastPayloadRef.current) void run.execute(lastPayloadRef.current);
  }

  const showEmpty = !run.loading && !run.error && !data;

  return (
    <div className="view-content">
      <h2>Fetch (efetch)</h2>

      <form className="card form-grid" onSubmit={onSubmit} noValidate>
        <div className="form-row">
          <label className="field" htmlFor="fetch-db">
            <span className="field-label">Database</span>
            <input
              id="fetch-db"
              className="field-input"
              list="fetch-db-hints"
              value={db}
              aria-invalid={dbTouched && !dbCheck.ok}
              onChange={(event) => setDb(event.target.value)}
              onBlur={() => setDbTouched(true)}
            />
            <datalist id="fetch-db-hints">
              {DATABASE_HINTS.map((hint) => (
                <option key={hint} value={hint} />
              ))}
            </datalist>
            {dbTouched && !dbCheck.ok && (
              <span className="field-error" role="alert">
                {dbCheck.message}
              </span>
            )}
          </label>

          <label className="field" htmlFor="fetch-format">
            <span className="field-label">Output format</span>
            <select
              id="fetch-format"
              className="field-select"
              value={format}
              onChange={(event) => {
                setFormatTouched(true);
                setFormat(event.target.value as FetchFormat);
              }}
            >
              {FETCH_FORMATS.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
            <span className="field-hint">Maps to efetch -format; XML formats offer parsed views.</span>
          </label>
        </div>

        <IdsOrHistoryFields idPrefix="fetch" form={source} />

        <div className="form-row">
          <label className="field" htmlFor="fetch-retmax">
            <span className="field-label">Record count (retmax)</span>
            <input
              id="fetch-retmax"
              className="field-input"
              inputMode="numeric"
              value={retmax}
              aria-invalid={rangeTouched && !retmaxCheck.ok}
              onChange={(event) => setRetmax(event.target.value)}
              onBlur={() => setRangeTouched(true)}
            />
            {rangeTouched && !retmaxCheck.ok && (
              <span className="field-error" role="alert">
                {retmaxCheck.message}
              </span>
            )}
          </label>

          <label className="field" htmlFor="fetch-retstart">
            <span className="field-label">Start offset (retstart)</span>
            <input
              id="fetch-retstart"
              className="field-input"
              inputMode="numeric"
              value={retstart}
              aria-invalid={rangeTouched && !retstartCheck.ok}
              onChange={(event) => setRetstart(event.target.value)}
              onBlur={() => setRangeTouched(true)}
            />
            {rangeTouched && !retstartCheck.ok && (
              <span className="field-error" role="alert">
                {retstartCheck.message}
              </span>
            )}
          </label>
        </div>

        {formError && (
          <p className="field-error" role="alert">
            {formError}
          </p>
        )}

        <div className="form-actions">
          <button type="submit" className="btn btn-primary" disabled={!valid || run.loading}>
            {run.loading ? 'Fetching…' : 'Run fetch'}
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={!run.loading}
            onClick={() => void run.cancel()}
          >
            Cancel
          </button>
        </div>
      </form>

      {run.loading && (
        <LoadingBlock message={run.progress?.message || 'Running efetch…'} percent={run.progress?.percent} />
      )}
      {run.error && <ErrorBanner error={run.error} onRetry={retry} />}
      {showEmpty && <EmptyState message="Run a fetch to see output here." />}

      {data && (
        <section className="card result-card" aria-label="Fetch result">
          <h3>Result</h3>
          <p className="result-count">
            {countText !== null && (
              <>
                <strong>{countText.split(' ')[0]}</strong>
                {countText.slice(countText.indexOf(' '))} ·{' '}
              </>
            )}
            format {data.format} · schema {data.parser.schema}
          </p>

          <WarningsList warnings={[...data.warnings, ...data.parser.warnings, ...truncationWarnings(data.raw)]} />
          <CommandMeta execution={data.execution} raw={data.raw} />

          {noRecords ? (
            <>
              <EmptyState message="No records were returned." />
              <RawOutputDetails raw={data.raw} />
            </>
          ) : (
            <>
              <ParserOutputPanel parser={data.parser} raw={data.raw} fallbackTable={fallbackTable} />
              <ExportControls resultId={data.requestId} defaultFilename={`entrez-fetch-${data.db}`} />
            </>
          )}
        </section>
      )}
    </div>
  );
}
