// src/renderer/views/SearchView.tsx
// Search (esearch) view: query builder, execution with cancel, result
// summary (count, IDs, query translation, warnings), ID selection, and
// follow-up actions (summary/fetch/links plus local history save).

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { SearchPayload, SearchResult } from '../../shared/domain';
import type { NewLocalHistoryEntry } from '../../shared/history';
import { SearchPayloadSchema } from '../../shared/schemas';
import { DATABASE_HINTS } from '../lib/databases';
import { truncationWarnings } from '../lib/format';
import {
  checkDb,
  checkEdirectDate,
  checkInt,
  checkTerm,
  firstSchemaIssue,
  normalizeDb,
  normalizeTerm,
  toInt,
} from '../lib/validation';
import { useCommandRun } from '../hooks/useCommandRun';
import { useUiStore } from '../stores/uiStore';
import { envelope } from '../lib/request';
import { ErrorBanner } from '../components/ErrorBanner';
import { WarningsList } from '../components/WarningsList';
import { LoadingBlock } from '../components/LoadingBlock';
import { EmptyState } from '../components/EmptyState';
import { CommandMeta } from '../components/CommandMeta';
import { DataTableView } from '../components/DataTableView';
import { RawOutputDetails } from '../components/RawOutputDetails';

const SORT_OPTIONS = ['relevance', 'pub date', 'Author', 'Journal', 'Title', 'Volume'] as const;

export function SearchView(): JSX.Element {
  const activeView = useUiStore((s) => s.activeView);
  const draft = useUiStore((s) => s.draft);
  const consumeDraft = useUiStore((s) => s.consumeDraft);
  const navigate = useUiStore((s) => s.navigate);
  const setNotice = useUiStore((s) => s.setNotice);

  const [db, setDb] = useState('pubmed');
  const [term, setTerm] = useState('');
  const [retmax, setRetmax] = useState('20');
  const [retstart, setRetstart] = useState('0');
  const [sort, setSort] = useState<string>('');
  const [datetype, setDatetype] = useState<string>('');
  const [mindate, setMindate] = useState('');
  const [maxdate, setMaxdate] = useState('');
  const [useHistory, setUseHistory] = useState(false);

  const [dbTouched, setDbTouched] = useState(false);
  const [termTouched, setTermTouched] = useState(false);
  const [rangeTouched, setRangeTouched] = useState(false);
  const [dateTouched, setDateTouched] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [saving, setSaving] = useState(false);

  const run = useCommandRun<SearchPayload, SearchResult>(window.entrezGui.search.run);
  const lastPayloadRef = useRef<SearchPayload | null>(null);

  const dbCheck = checkDb(db);
  const termCheck = checkTerm(term);
  const retmaxCheck = checkInt(retmax, 1, 10_000, 'Result count');
  const retstartCheck = checkInt(retstart, 0, 999_999, 'Start offset');
  const mindateCheck = checkEdirectDate(mindate, 'Start date');
  const maxdateCheck = checkEdirectDate(maxdate, 'End date');
  const valid =
    dbCheck.ok && termCheck.ok && retmaxCheck.ok && retstartCheck.ok && mindateCheck.ok && maxdateCheck.ok;

  // Recall a saved search draft (History view replay).
  useEffect(() => {
    if (!draft || activeView !== 'search') return;
    if (draft.db) setDb(draft.db);
    const params = draft.params;
    if (params) {
      if (typeof params.term === 'string') setTerm(params.term);
      if (typeof params.retmax === 'number') setRetmax(String(params.retmax));
      if (typeof params.retstart === 'number') setRetstart(String(params.retstart));
      if (typeof params.sort === 'string') setSort(params.sort);
      if (typeof params.datetype === 'string') setDatetype(params.datetype);
      if (typeof params.mindate === 'string') setMindate(params.mindate);
      if (typeof params.maxdate === 'string') setMaxdate(params.maxdate);
      if (params.useHistory === true) setUseHistory(true);
    }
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

  const selectedIds = useMemo(() => Array.from(selected), [selected]);

  function buildPayload(): SearchPayload | null {
    if (!valid) return null;
    const payload: SearchPayload = { db: normalizeDb(db), term: normalizeTerm(term) };
    const retmaxValue = toInt(retmax);
    const retstartValue = toInt(retstart);
    if (retmaxValue !== undefined) payload.retmax = retmaxValue;
    if (retstartValue !== undefined) payload.retstart = retstartValue;
    if (sort) payload.sort = sort as SearchPayload['sort'];
    if (datetype) payload.datetype = datetype as SearchPayload['datetype'];
    if (mindate.trim()) payload.mindate = mindate.trim();
    if (maxdate.trim()) payload.maxdate = maxdate.trim();
    if (useHistory) payload.useHistory = true;
    const parsed = SearchPayloadSchema.safeParse(payload);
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
    setTermTouched(true);
    setRangeTouched(true);
    setDateTouched(true);
    const payload = buildPayload();
    if (!payload) return;
    lastPayloadRef.current = payload;
    void run.execute(payload);
  }

  function retry(): void {
    if (lastPayloadRef.current) void run.execute(lastPayloadRef.current);
  }

  function followUp(view: 'summary' | 'fetch' | 'links'): void {
    navigate(view, { ids: selectedIds, db: normalizeDb(db) });
  }

  function saveToHistory(): void {
    if (!data) return;
    const label = `Search ${normalizeDb(db)}: ${term.trim().slice(0, 60)}`;
    const params: NewLocalHistoryEntry['request']['params'] = { term: normalizeTerm(term) };
    const retmaxValue = toInt(retmax);
    const retstartValue = toInt(retstart);
    if (retmaxValue !== undefined) params.retmax = retmaxValue;
    if (retstartValue !== undefined) params.retstart = retstartValue;
    if (sort) params.sort = sort;
    if (datetype) params.datetype = datetype;
    if (mindate.trim()) params.mindate = mindate.trim();
    if (maxdate.trim()) params.maxdate = maxdate.trim();
    if (useHistory) params.useHistory = true;

    const entry: NewLocalHistoryEntry = {
      kind: 'local',
      operation: 'search',
      label: label.slice(0, 120),
      db: normalizeDb(db),
      request: {
        operation: 'search',
        db: normalizeDb(db),
        summary: normalizeTerm(term).slice(0, 512),
        params,
      },
      summary: {
        count: data.count,
        idsPreview: data.ids.slice(0, 20),
        truncated: data.ids.length < data.count,
      },
    };

    setSaving(true);
    void (async () => {
      try {
        const res = await window.entrezGui.history.save(envelope({ entry }));
        if (res.ok) setNotice('Search saved to local history.');
        else setNotice(`Could not save to history: ${res.error.message}`);
      } catch {
        setNotice('Could not save to history.');
      } finally {
        setSaving(false);
      }
    })();
  }

  const showLoading = run.loading;
  const showEmpty = !run.loading && !run.error && !data;

  return (
    <div className="view-content">
      <h2>Search (esearch)</h2>

      <form className="card form-grid" onSubmit={onSubmit} noValidate>
        <div className="form-row">
          <label className="field" htmlFor="search-db">
            <span className="field-label">Database</span>
            <input
              id="search-db"
              className="field-input"
              list="search-db-hints"
              value={db}
              aria-invalid={dbTouched && !dbCheck.ok}
              onChange={(event) => setDb(event.target.value)}
              onBlur={() => setDbTouched(true)}
            />
            <datalist id="search-db-hints">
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

          <label className="field" htmlFor="search-retmax">
            <span className="field-label">Result count (retmax)</span>
            <input
              id="search-retmax"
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

          <label className="field" htmlFor="search-retstart">
            <span className="field-label">Start offset (retstart)</span>
            <input
              id="search-retstart"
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

        <label className="field" htmlFor="search-term">
          <span className="field-label">Search term</span>
          <textarea
            id="search-term"
            className="field-textarea"
            rows={3}
            value={term}
            aria-invalid={termTouched && !termCheck.ok}
            onChange={(event) => setTerm(event.target.value)}
            onBlur={() => setTermTouched(true)}
          />
          <span className="field-hint">
            Full query syntax is accepted, for example: insulin [PROT] AND rodents [ORGN].
          </span>
          {termTouched && !termCheck.ok && (
            <span className="field-error" role="alert">
              {termCheck.message}
            </span>
          )}
        </label>

        <div className="form-row">
          <label className="field" htmlFor="search-sort">
            <span className="field-label">Sort</span>
            <select id="search-sort" className="field-select" value={sort} onChange={(event) => setSort(event.target.value)}>
              <option value="">Default</option>
              {SORT_OPTIONS.map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>

          <label className="field" htmlFor="search-datetype">
            <span className="field-label">Date field</span>
            <select
              id="search-datetype"
              className="field-select"
              value={datetype}
              onChange={(event) => setDatetype(event.target.value)}
            >
              <option value="">No date filter</option>
              <option value="pdat">Publication date</option>
              <option value="edat">Entrez date</option>
              <option value="mdat">Modification date</option>
            </select>
          </label>

          <label className="field" htmlFor="search-mindate">
            <span className="field-label">From date</span>
            <input
              id="search-mindate"
              className="field-input"
              placeholder="2020 or 2020/05 or 2020/05/17"
              value={mindate}
              aria-invalid={dateTouched && !mindateCheck.ok}
              onChange={(event) => setMindate(event.target.value)}
              onBlur={() => setDateTouched(true)}
            />
          </label>

          <label className="field" htmlFor="search-maxdate">
            <span className="field-label">To date</span>
            <input
              id="search-maxdate"
              className="field-input"
              placeholder="2024 or 2024/12 or 2024/12/31"
              value={maxdate}
              aria-invalid={dateTouched && !maxdateCheck.ok}
              onChange={(event) => setMaxdate(event.target.value)}
              onBlur={() => setDateTouched(true)}
            />
          </label>
        </div>

        {dateTouched && (!mindateCheck.ok || !maxdateCheck.ok) && (
          <p className="field-error" role="alert">
            {mindateCheck.ok ? maxdateCheck.message : mindateCheck.message}
          </p>
        )}

        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={useHistory}
            onChange={(event) => setUseHistory(event.target.checked)}
          />
          <span>Use NCBI history server (creates a WebEnv session for later retrieval)</span>
        </label>

        {formError && (
          <p className="field-error" role="alert">
            {formError}
          </p>
        )}

        <div className="form-actions">
          <button type="submit" className="btn btn-primary" disabled={!valid || run.loading}>
            {run.loading ? 'Searching…' : 'Run search'}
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

      {showLoading && (
        <LoadingBlock message={run.progress?.message || 'Running esearch…'} percent={run.progress?.percent} />
      )}
      {run.error && <ErrorBanner error={run.error} onRetry={retry} />}

      {showEmpty && <EmptyState message="Run a search to see results here." />}

      {data && (
        <section className="card result-card" aria-label="Search result">
          <h3>Result</h3>
          <p className="result-count">
            <strong>{data.count.toLocaleString('en-US')}</strong> results matched · showing {data.ids.length}{' '}
            starting at {data.retstart}
          </p>

          {data.webEnv && typeof data.queryKey === 'number' && (
            <p className="success-note" role="status">
              NCBI history session created (query key {data.queryKey}).
            </p>
          )}

          {data.queryTranslation && (
            <div className="query-translation">
              <h4>Query translation</h4>
              <pre className="output-pre">{data.queryTranslation}</pre>
            </div>
          )}

          <WarningsList warnings={[...data.warnings, ...truncationWarnings(data.raw)]} />
          <CommandMeta execution={data.execution} raw={data.raw} />

          <h4>Returned IDs</h4>
          {data.ids.length === 0 ? (
            <EmptyState message="The search matched no IDs in this page." />
          ) : (
            <DataTableView
              key={data.requestId}
              caption="Search result IDs"
              columns={[{ key: 'uid', header: 'UID' }]}
              rows={data.ids.map((id) => ({ uid: id }))}
              rowKey={(_row, index) => data.ids[index]}
              selection={{ selected, onToggle: toggleSelected, onSelectPage: selectPage }}
            />
          )}

          <div className="action-row">
            <button
              type="button"
              className="btn btn-secondary"
              disabled={selectedIds.length === 0}
              onClick={() => followUp('summary')}
            >
              Summarize selected ({selectedIds.length})
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={selectedIds.length === 0}
              onClick={() => followUp('fetch')}
            >
              Fetch selected ({selectedIds.length})
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={selectedIds.length === 0}
              onClick={() => followUp('links')}
            >
              Link selected ({selectedIds.length})
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={saving}
              onClick={saveToHistory}
            >
              {saving ? 'Saving…' : 'Save query to history'}
            </button>
          </div>

          <RawOutputDetails raw={data.raw} />
        </section>
      )}
    </div>
  );
}
