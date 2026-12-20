// src/renderer/views/SearchView.tsx
// Search (esearch) view: query builder, execution with cancel, result
// summary (count, query translation, warnings), a table of UID, title,
// authors, and year with Previous/Next paging, ID selection, and follow-up
// actions (summary/fetch/links plus local history save).

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { SearchPayload, SearchRecord, SearchResult } from '../../shared/domain';
import type { NewLocalHistoryEntry } from '../../shared/history';
import { SearchPayloadSchema } from '../../shared/schemas';
import { DATABASE_HINTS } from '../lib/databases';
import { truncationWarnings } from '../lib/format';
import {
  checkDb,
  checkEdirectDate,
  checkTerm,
  firstSchemaIssue,
  normalizeDb,
  normalizeTerm,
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

const SORT_OPTIONS = ['relevance', 'pub date', 'Author', 'Journal'] as const;
const PAGE_SIZES = [10, 20, 50, 100] as const;
const DEFAULT_PAGE_SIZE = 20;
/** PubMed serves only records 1..9,999 of a result. */
const PUBMED_MAX_RECORDS = 9_999;
const MAX_AUTHORS_SHOWN = 3;

interface ShownResult {
  data: SearchResult;
  payload: SearchPayload;
}

function authorsText(authors: string[] | undefined): string {
  if (!authors || authors.length === 0) return '';
  const head = authors.slice(0, MAX_AUTHORS_SHOWN).join(', ');
  return authors.length > MAX_AUTHORS_SHOWN ? `${head}, et al.` : head;
}

function recordsOf(data: SearchResult): SearchRecord[] {
  return data.records ?? data.ids.map((uid) => ({ uid }));
}

export function SearchView(): JSX.Element {
  const activeView = useUiStore((s) => s.activeView);
  const draft = useUiStore((s) => s.draft);
  const consumeDraft = useUiStore((s) => s.consumeDraft);
  const navigate = useUiStore((s) => s.navigate);
  const setNotice = useUiStore((s) => s.setNotice);

  const [db, setDb] = useState('pubmed');
  const [term, setTerm] = useState('');
  const [pageSize, setPageSize] = useState<number>(DEFAULT_PAGE_SIZE);
  // Offset restored from a saved search; used by the next run, then cleared.
  const [replayOffset, setReplayOffset] = useState(0);
  const [sort, setSort] = useState<string>('');
  const [datetype, setDatetype] = useState<string>('');
  const [mindate, setMindate] = useState('');
  const [maxdate, setMaxdate] = useState('');
  const [useHistory, setUseHistory] = useState(false);

  const [dbTouched, setDbTouched] = useState(false);
  const [termTouched, setTermTouched] = useState(false);
  const [dateTouched, setDateTouched] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [saving, setSaving] = useState(false);
  // The last successful result with the payload that produced it. It stays on
  // screen (with paging disabled) while the next page loads.
  const [shown, setShown] = useState<ShownResult | null>(null);
  // Session of the first page of a search; page changes do not create new ones.
  const [session, setSession] = useState<number | null>(null);

  const run = useCommandRun<SearchPayload, SearchResult>(window.entrezGui.search.run);
  const lastAttemptRef = useRef<{ payload: SearchPayload; pageChange: boolean } | null>(null);

  const dbCheck = checkDb(db);
  const termCheck = checkTerm(term);
  const mindateCheck = checkEdirectDate(mindate, 'Start date');
  const maxdateCheck = checkEdirectDate(maxdate, 'End date');
  const valid = dbCheck.ok && termCheck.ok && mindateCheck.ok && maxdateCheck.ok;

  // Recall a saved search draft (History view replay).
  useEffect(() => {
    if (!draft || activeView !== 'search') return;
    if (draft.db) setDb(draft.db);
    const params = draft.params;
    if (params) {
      if (typeof params.term === 'string') setTerm(params.term);
      if (typeof params.retmax === 'number' && params.retmax >= 1) setPageSize(params.retmax);
      if (typeof params.retstart === 'number' && params.retstart >= 0) setReplayOffset(params.retstart);
      if (typeof params.sort === 'string') setSort(params.sort === 'default' ? '' : params.sort);
      if (typeof params.datetype === 'string') setDatetype(params.datetype);
      if (typeof params.mindate === 'string') setMindate(params.mindate);
      if (typeof params.maxdate === 'string') setMaxdate(params.maxdate);
      if (params.useHistory === true) setUseHistory(true);
    }
    consumeDraft();
  }, [draft, activeView, consumeDraft]);

  const data = shown?.data ?? null;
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
    const payload: SearchPayload = {
      db: normalizeDb(db),
      term: normalizeTerm(term),
      retmax: pageSize,
      retstart: replayOffset,
    };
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
    setDateTouched(true);
    const payload = buildPayload();
    if (!payload) return;
    setReplayOffset(0);
    void execute(payload, false);
  }

  /** Runs a payload. A new search resets the view; a page change keeps the result and session on screen. */
  async function execute(payload: SearchPayload, pageChange: boolean): Promise<void> {
    lastAttemptRef.current = { payload, pageChange };
    if (!pageChange) {
      setShown(null);
      setSession(null);
    }
    const res = await run.execute(payload);
    if (!res.ok) return;
    setShown({ data: res.data, payload });
    if (!pageChange) setSession(res.data.webEnv && typeof res.data.queryKey === 'number' ? res.data.queryKey : null);
  }

  function retry(): void {
    const attempt = lastAttemptRef.current;
    if (attempt) void execute(attempt.payload, attempt.pageChange);
  }

  /** Reruns the last executed payload (not unsaved form edits) at another offset, without a new history session. */
  function goToOffset(retstart: number): void {
    if (!shown) return;
    const { useHistory: _omitted, ...rest } = shown.payload;
    void _omitted;
    void execute({ ...rest, retstart }, true);
  }

  function followUp(view: 'summary' | 'fetch' | 'links'): void {
    navigate(view, { ids: selectedIds, db: shown?.payload.db ?? normalizeDb(db) });
  }

  function saveToHistory(): void {
    if (!data || !shown) return;
    // Save what produced the result on screen, not unsaved form edits.
    const executed = shown.payload;
    const label = `Search ${executed.db}: ${executed.term.slice(0, 60)}`;
    const params: NewLocalHistoryEntry['request']['params'] = { term: executed.term };
    if (executed.retmax !== undefined) params.retmax = executed.retmax;
    if (executed.retstart !== undefined) params.retstart = executed.retstart;
    if (executed.sort) params.sort = executed.sort;
    if (executed.datetype) params.datetype = executed.datetype;
    if (executed.mindate) params.mindate = executed.mindate;
    if (executed.maxdate) params.maxdate = executed.maxdate;
    if (executed.useHistory || session !== null) params.useHistory = true;

    const entry: NewLocalHistoryEntry = {
      kind: 'local',
      operation: 'search',
      label: label.slice(0, 120),
      db: executed.db,
      request: {
        operation: 'search',
        db: executed.db,
        summary: executed.term.slice(0, 512),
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

  // Paging works on the executed payload, never on unsaved form edits.
  const executedPageSize = shown?.payload.retmax ?? DEFAULT_PAGE_SIZE;
  const pubmedCapped = data !== null && shown?.payload.db === 'pubmed' && data.count > PUBMED_MAX_RECORDS;
  const reachable = data === null ? 0 : pubmedCapped ? PUBMED_MAX_RECORDS : data.count;
  const hasPrevious = data !== null && data.retstart > 0;
  const hasNext = data !== null && data.retstart + executedPageSize < reachable;
  const records = data ? recordsOf(data) : [];
  const columns = [
    { key: 'uid', header: 'UID', noWrap: true },
    ...(records.some((r) => r.title) ? [{ key: 'title', header: 'Title' }] : []),
    ...(records.some((r) => r.authors && r.authors.length > 0) ? [{ key: 'authors', header: 'Authors' }] : []),
    ...(records.some((r) => r.year) ? [{ key: 'year', header: 'Year', noWrap: true }] : []),
  ];
  const rows = records.map((r) => ({ uid: r.uid, title: r.title ?? '', authors: authorsText(r.authors), year: r.year ?? '' }));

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

          <label className="field" htmlFor="search-page-size">
            <span className="field-label">Results per page</span>
            <select
              id="search-page-size"
              className="field-select"
              value={pageSize}
              onChange={(event) => setPageSize(Number(event.target.value))}
            >
              {(PAGE_SIZES as readonly number[]).includes(pageSize)
                ? null
                : <option value={pageSize}>{pageSize}</option>}
              {PAGE_SIZES.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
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
            onChange={(event) => {
              setTerm(event.target.value);
              setReplayOffset(0);
            }}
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
              {sort && !(SORT_OPTIONS as readonly string[]).includes(sort) && (
                <option value={sort}>{sort} (ignored by NCBI)</option>
              )}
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
            <strong>{data.count.toLocaleString('en-US')}</strong> results matched
          </p>
          <p className="muted page-range">
            {data.ids.length === 0
              ? 'Showing 0 of '
              : `Showing ${(data.retstart + 1).toLocaleString('en-US')}-${(data.retstart + data.ids.length).toLocaleString('en-US')} of `}
            {data.count.toLocaleString('en-US')}
          </p>
          {pubmedCapped && (
            <p className="muted" role="note">
              PubMed returns only the first {PUBMED_MAX_RECORDS.toLocaleString('en-US')} records of a search.
            </p>
          )}

          {session !== null && (
            <p className="success-note" role="status">
              NCBI history session created (query key {session}).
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

          <h4>Records on this page</h4>
          {data.ids.length === 0 ? (
            <EmptyState message="The search matched no IDs in this page." />
          ) : (
            <DataTableView
              key={data.requestId}
              caption="Search results"
              columns={columns}
              rows={rows}
              rowKey={(_row, index) => data.ids[index]}
              selection={{ selected, onToggle: toggleSelected, onSelectPage: selectPage }}
              pageSize={100}
              hideSinglePagePagination
            />
          )}

          <div className="pagination" role="group" aria-label="Search pages">
            <button
              type="button"
              className="btn btn-secondary btn-small"
              disabled={run.loading || !hasPrevious}
              onClick={() => goToOffset(Math.max(0, data.retstart - executedPageSize))}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-small"
              disabled={run.loading || !hasNext}
              onClick={() => goToOffset(data.retstart + executedPageSize)}
            >
              Next
            </button>
          </div>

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
