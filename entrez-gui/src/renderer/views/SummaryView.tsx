// src/renderer/views/SummaryView.tsx
// Summary (esummary) view: database plus explicit IDs or a saved NCBI
// history session, structured row table with selection, and follow-up fetch.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { SummaryPayload, SummaryResult } from '../../shared/domain';
import { SummaryPayloadSchema } from '../../shared/schemas';
import { LIMITS } from '../../shared/limits';
import { DATABASE_HINTS } from '../lib/databases';
import { truncationWarnings } from '../lib/format';
import { authorsCellText } from '../lib/authors';
import { checkDb, checkInt, firstSchemaIssue, normalizeDb, toInt } from '../lib/validation';
import { useCommandRun } from '../hooks/useCommandRun';
import { useIdsOrHistoryForm } from '../hooks/useIdsOrHistoryForm';
import { useUiStore } from '../stores/uiStore';
import { ErrorBanner } from '../components/ErrorBanner';
import { WarningsList } from '../components/WarningsList';
import { LoadingBlock } from '../components/LoadingBlock';
import { EmptyState } from '../components/EmptyState';
import { CommandMeta } from '../components/CommandMeta';
import { DataTableView, type TableColumn } from '../components/DataTableView';
import { RawOutputDetails } from '../components/RawOutputDetails';
import { IdsOrHistoryFields } from '../components/IdsOrHistoryFields';

export function SummaryView(): JSX.Element {
  const activeView = useUiStore((s) => s.activeView);
  const draft = useUiStore((s) => s.draft);
  const consumeDraft = useUiStore((s) => s.consumeDraft);
  const navigate = useUiStore((s) => s.navigate);
  const source = useIdsOrHistoryForm('summary');

  const [db, setDb] = useState('pubmed');
  const [dbTouched, setDbTouched] = useState(false);
  const [retmax, setRetmax] = useState('20');
  const [retstart, setRetstart] = useState('0');
  const [rangeTouched, setRangeTouched] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());

  const run = useCommandRun<SummaryPayload, SummaryResult>(window.entrezGui.summary.run);
  const lastPayloadRef = useRef<SummaryPayload | null>(null);

  const dbCheck = checkDb(db);
  const retmaxCheck = checkInt(retmax, 1, 10_000, 'Result count');
  const retstartCheck = checkInt(retstart, 0, 999_999, 'Start offset');
  const valid = dbCheck.ok && retmaxCheck.ok && retstartCheck.ok && source.sourceValid;

  // Recall a draft (history replay or follow-up from search/links).
  useEffect(() => {
    if (!draft || activeView !== 'summary') return;
    if (draft.db) setDb(draft.db);
    consumeDraft();
  }, [draft, activeView, consumeDraft]);

  const data = run.data;
  useEffect(() => {
    setSelected(new Set());
  }, [data?.requestId]);

  const toggleSelected = useCallback((key: string) => {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }, []);

  const selectPage = useCallback((keys: string[], on: boolean) => {
    setSelected((prev) => {
      const next = new Set(prev);
      for (const key of keys) {
        if (on) next.add(key);
        else next.delete(key);
      }
      return next;
    });
  }, []);

  // Id repeats the uid in esummary rows; hide it only when it does so in every row.
  const hideId = useMemo(
    () => (data?.rows.length ?? 0) > 0 && (data?.rows ?? []).every((row) => String(row.fields.Id ?? '') === row.uid),
    [data],
  );

  const columns = useMemo<TableColumn[]>(() => {
    if (!data || data.rows.length === 0) return [{ key: 'uid', header: 'uid' }];
    const keys = new Set<string>();
    for (const row of data.rows) {
      for (const key of Object.keys(row.fields)) {
        if (key === 'uid' || (hideId && key === 'Id')) continue;
        keys.add(key);
      }
      if (keys.size >= LIMITS.MAX_COLUMNS - 1) break;
    }
    return [
      { key: 'uid', header: 'uid' },
      ...Array.from(keys)
        .slice(0, LIMITS.MAX_COLUMNS - 1)
        .map((key): TableColumn => (key === 'Authors' ? { key, header: key, render: authorsCellText } : { key, header: key })),
    ];
  }, [data, hideId]);

  const displayRows = useMemo(() => {
    if (!data) return [];
    return data.rows.map((row) => ({ ...row.fields, uid: row.uid }));
  }, [data]);

  function buildPayload(): SummaryPayload | null {
    if (!valid) return null;
    const resolved = source.resolve();
    if (!resolved) return null;
    const payload: SummaryPayload = { db: normalizeDb(db), ...resolved };
    const retmaxValue = toInt(retmax);
    const retstartValue = toInt(retstart);
    if (retmaxValue !== undefined) payload.retmax = retmaxValue;
    if (retstartValue !== undefined) payload.retstart = retstartValue;
    const parsed = SummaryPayloadSchema.safeParse(payload);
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

  function fetchSelected(): void {
    navigate('fetch', { ids: Array.from(selected), db: normalizeDb(db) });
  }

  const showEmpty = !run.loading && !run.error && !data;

  return (
    <div className="view-content">
      <h2>Summary (esummary)</h2>

      <form className="card form-grid" onSubmit={onSubmit} noValidate>
        <label className="field" htmlFor="summary-db">
          <span className="field-label">Database</span>
          <input
            id="summary-db"
            className="field-input"
            list="summary-db-hints"
            value={db}
            aria-invalid={dbTouched && !dbCheck.ok}
            onChange={(event) => setDb(event.target.value)}
            onBlur={() => setDbTouched(true)}
          />
          <datalist id="summary-db-hints">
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

        <IdsOrHistoryFields idPrefix="summary" form={source} />

        <div className="form-row">
          <label className="field" htmlFor="summary-retmax">
            <span className="field-label">Result count (retmax)</span>
            <input
              id="summary-retmax"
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

          <label className="field" htmlFor="summary-retstart">
            <span className="field-label">Start offset (retstart)</span>
            <input
              id="summary-retstart"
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
            {run.loading ? 'Summarizing…' : 'Run summary'}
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
        <LoadingBlock message={run.progress?.message || 'Running esummary…'} percent={run.progress?.percent} />
      )}
      {run.error && <ErrorBanner error={run.error} onRetry={retry} />}
      {showEmpty && <EmptyState message="Run a summary to see structured rows here." />}

      {data && (
        <section className="card result-card" aria-label="Summary result">
          <h3>Result</h3>
          <p className="result-count">
            <strong>{data.rows.length}</strong> of {data.totalRows} rows for {data.db}
          </p>

          <WarningsList warnings={[...data.warnings, ...truncationWarnings(data.raw)]} />
          <CommandMeta execution={data.execution} raw={data.raw} />

          {data.rows.length === 0 ? (
            <EmptyState message="No summary rows were returned." />
          ) : (
            <DataTableView
              key={data.requestId}
              caption="Summary rows"
              columns={columns}
              rows={displayRows}
              rowKey={(row) => String(row.uid ?? '')}
              selection={{ selected, onToggle: toggleSelected, onSelectPage: selectPage }}
            />
          )}

          <div className="action-row">
            <button
              type="button"
              className="btn btn-secondary"
              disabled={selected.size === 0}
              onClick={fetchSelected}
            >
              Fetch selected ({selected.size})
            </button>
          </div>

          <RawOutputDetails raw={data.raw} />
        </section>
      )}
    </div>
  );
}
