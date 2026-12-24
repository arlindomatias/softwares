// src/renderer/views/HistoryView.tsx
// History view: NCBI WebEnv/query_key sessions and local saved requests.
// Supports replay/recall into other views, delete/clear with confirmation,
// raw snapshot inspection, and JSON export/import of local entries.

import { useEffect, useState } from 'react';
import type {
  HistoryEntry,
  HistoryOperation,
  LocalHistoryEntry,
} from '../../shared/history';
import type { HistoryExportDocumentV1 } from '../../shared/export';
import type { NormalizedError, RawOutput } from '../../shared/errors';
import type { ViewDraft, ViewId } from '../stores/uiStore';
import { envelope } from '../lib/request';
import { formatTimestamp, truncate } from '../lib/format';
import { useUiStore } from '../stores/uiStore';
import { useHistoryStore } from '../stores/historyStore';
import { ErrorBanner } from '../components/ErrorBanner';
import { LoadingBlock } from '../components/LoadingBlock';
import { EmptyState } from '../components/EmptyState';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { JsonDialog } from '../components/JsonDialog';
import { RawOutputDetails } from '../components/RawOutputDetails';

const OPERATION_VIEW: Record<HistoryOperation, ViewId> = {
  search: 'search',
  summary: 'summary',
  fetch: 'fetch',
  links: 'links',
  epost: 'fetch',
  free: 'free',
};

type Filter = 'all' | 'ncbi' | 'local';

function draftFromLocal(entry: LocalHistoryEntry): ViewDraft {
  const params = entry.request.params;
  const draft: ViewDraft = { db: entry.request.db, params };
  if (Array.isArray(params.ids)) {
    draft.ids = params.ids.map((value) => String(value));
  } else if (typeof params.ids === 'string') {
    draft.ids = params.ids.split(/[\s,]+/).filter((token) => token.length > 0);
  }
  if (typeof params.webEnv === 'string' && typeof params.queryKey === 'number') {
    draft.webEnv = params.webEnv;
    draft.queryKey = params.queryKey;
  }
  return draft;
}

export function HistoryView(): JSX.Element {
  const entries = useHistoryStore((s) => s.entries);
  const loading = useHistoryStore((s) => s.loading);
  const error = useHistoryStore((s) => s.error);
  const refresh = useHistoryStore((s) => s.refresh);
  const removeEntry = useHistoryStore((s) => s.removeEntry);
  const clearLocalEntries = useHistoryStore((s) => s.clearLocalEntries);
  const setEntries = useHistoryStore((s) => s.setEntries);
  const navigate = useUiStore((s) => s.navigate);
  const setNotice = useUiStore((s) => s.setNotice);

  const [filter, setFilter] = useState<Filter>('all');
  const [pendingDelete, setPendingDelete] = useState<HistoryEntry | null>(null);
  const [pendingClear, setPendingClear] = useState(false);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<NormalizedError | null>(null);
  const [rawView, setRawView] = useState<{ entry: HistoryEntry; raw: RawOutput } | null>(null);
  const [exportText, setExportText] = useState<string | null>(null);
  const [exportError, setExportError] = useState<NormalizedError | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [importText, setImportText] = useState('');
  const [importMode, setImportMode] = useState<'merge' | 'replace'>('merge');
  const [importError, setImportError] = useState<NormalizedError | null>(null);
  const [importLocalError, setImportLocalError] = useState<string | null>(null);
  const [importBusy, setImportBusy] = useState(false);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const visible = entries.filter((entry) => filter === 'all' || entry.kind === filter);

  async function touch(entry: HistoryEntry): Promise<void> {
    try {
      await window.entrezGui.history.touch(envelope({ historyId: entry.id }));
    } catch {
      // Touching is best-effort bookkeeping; replay continues either way.
    }
  }

  function useSession(entry: HistoryEntry, view: 'summary' | 'fetch'): void {
    if (entry.kind !== 'ncbi') return;
    void touch(entry);
    navigate(view, {
      db: entry.db,
      webEnv: entry.webEnv,
      queryKey: entry.queryKey,
      label: entry.label,
    });
  }

  function recall(entry: HistoryEntry): void {
    if (entry.kind !== 'local') return;
    void touch(entry);
    navigate(OPERATION_VIEW[entry.request.operation], draftFromLocal(entry));
  }

  async function confirmDelete(): Promise<void> {
    const entry = pendingDelete;
    if (!entry || busy) return;
    setBusy(true);
    setActionError(null);
    try {
      const res = await window.entrezGui.history.delete(envelope({ historyId: entry.id }));
      if (res.ok) {
        removeEntry(entry.id);
        setNotice(`Deleted history entry "${entry.label}".`);
        setPendingDelete(null);
      } else {
        setActionError(res.error);
      }
    } catch {
      setActionError({
        code: 'INTERNAL_ERROR',
        message: 'The delete request failed unexpectedly.',
        stage: 'unknown',
        retryable: false,
        correlationId: 'history-delete-failure',
      });
    } finally {
      setBusy(false);
    }
  }

  async function confirmClear(): Promise<void> {
    if (busy) return;
    setBusy(true);
    setActionError(null);
    try {
      const res = await window.entrezGui.history.clearLocal(envelope({}));
      if (res.ok) {
        clearLocalEntries();
        setNotice(`Cleared ${res.data.removed} local history entries.`);
        setPendingClear(false);
      } else {
        setActionError(res.error);
      }
    } catch {
      setActionError({
        code: 'INTERNAL_ERROR',
        message: 'The clear request failed unexpectedly.',
        stage: 'unknown',
        retryable: false,
        correlationId: 'history-clear-failure',
      });
    } finally {
      setBusy(false);
    }
  }

  async function openRaw(entry: HistoryEntry): Promise<void> {
    setActionError(null);
    try {
      const res = await window.entrezGui.history.getRaw(envelope({ historyId: entry.id }));
      if (res.ok) setRawView({ entry, raw: res.data.raw });
      else setActionError(res.error);
    } catch {
      setActionError({
        code: 'INTERNAL_ERROR',
        message: 'The raw snapshot request failed unexpectedly.',
        stage: 'unknown',
        retryable: false,
        correlationId: 'history-raw-failure',
      });
    }
  }

  async function exportDocument(): Promise<void> {
    setExportError(null);
    try {
      const res = await window.entrezGui.history.exportDocument(envelope({}));
      if (res.ok) setExportText(JSON.stringify(res.data, null, 2));
      else setExportError(res.error);
    } catch {
      setExportError({
        code: 'INTERNAL_ERROR',
        message: 'The export request failed unexpectedly.',
        stage: 'unknown',
        retryable: false,
        correlationId: 'history-export-failure',
      });
    }
  }

  function confirmImport(): void {
    setImportLocalError(null);
    setImportError(null);
    let document: HistoryExportDocumentV1;
    try {
      const parsed: unknown = JSON.parse(importText);
      document = parsed as HistoryExportDocumentV1;
    } catch {
      setImportLocalError('The text is not valid JSON.');
      return;
    }
    setImportBusy(true);
    void (async () => {
      try {
        const res = await window.entrezGui.history.importDocument(envelope({ document, mode: importMode }));
        if (res.ok) {
          setEntries(res.data.entries);
          setImportOpen(false);
          setImportText('');
          setNotice('History imported.');
        } else {
          setImportError(res.error);
        }
      } catch {
        setImportLocalError('The import request failed unexpectedly.');
      } finally {
        setImportBusy(false);
      }
    })();
  }

  return (
    <div className="view-content">
      <h2>History</h2>

      <div className="toolbar">
        <div className="toggle-group" role="group" aria-label="Filter history">
          {(['all', 'ncbi', 'local'] as const).map((value) => (
            <button
              key={value}
              type="button"
              className={`toggle-btn${filter === value ? ' toggle-btn-active' : ''}`}
              aria-pressed={filter === value}
              onClick={() => setFilter(value)}
            >
              {value === 'all' ? 'All' : value === 'ncbi' ? 'NCBI sessions' : 'Local'}
            </button>
          ))}
        </div>
        <div className="action-row">
          <button type="button" className="btn btn-secondary" onClick={() => void refresh()}>
            Refresh
          </button>
          <button type="button" className="btn btn-secondary" onClick={() => void exportDocument()}>
            Export…
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              setImportLocalError(null);
              setImportError(null);
              setImportOpen(true);
            }}
          >
            Import…
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={!entries.some((entry) => entry.kind === 'local')}
            onClick={() => setPendingClear(true)}
          >
            Clear local history
          </button>
        </div>
      </div>

      {actionError && <ErrorBanner error={actionError} />}
      {error && <ErrorBanner error={error} onRetry={() => void refresh()} />}
      {loading && entries.length === 0 && <LoadingBlock message="Loading history…" />}

      {rawView && (
        <section className="card" aria-label="Raw snapshot">
          <div className="raw-toolbar">
            <h3>Raw snapshot — {rawView.entry.label}</h3>
            <button type="button" className="btn btn-secondary" onClick={() => setRawView(null)}>
              Close
            </button>
          </div>
          <RawOutputDetails raw={rawView.raw} />
        </section>
      )}

      {!loading && !error && visible.length === 0 && (
        <EmptyState message="No history entries yet. Save a search or run a command with history enabled." />
      )}

      <div className="history-list">
        {visible.map((entry) => (
          <article className="card history-entry" key={entry.id} aria-label={`History entry: ${entry.label}`}>
            <div className="entry-head">
              <span className={`badge${entry.kind === 'ncbi' ? ' badge-info' : ''}`}>
                {entry.kind === 'ncbi' ? 'NCBI session' : 'Local'}
              </span>
              <h3>{entry.label}</h3>
              <span className="muted">{entry.db}</span>
            </div>

            <dl className="meta-grid">
              <div className="meta-item">
                <dt>Created</dt>
                <dd>{formatTimestamp(entry.createdAt)}</dd>
              </div>
              <div className="meta-item">
                <dt>Last used</dt>
                <dd>{formatTimestamp(entry.lastUsedAt)}</dd>
              </div>
              {entry.kind === 'ncbi' ? (
                <>
                  <div className="meta-item">
                    <dt>Results</dt>
                    <dd>{entry.count}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>Query key</dt>
                    <dd>{entry.queryKey}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>WebEnv</dt>
                    <dd className="mono">{truncate(entry.webEnv, 24)}</dd>
                  </div>
                </>
              ) : (
                <>
                  <div className="meta-item">
                    <dt>Operation</dt>
                    <dd>{entry.request.operation}</dd>
                  </div>
                  <div className="meta-item">
                    <dt>Results</dt>
                    <dd>{entry.summary.count}</dd>
                  </div>
                  {entry.rawRef && (
                    <div className="meta-item">
                      <dt>Raw snapshot</dt>
                      <dd className="mono">{entry.rawRef}</dd>
                    </div>
                  )}
                </>
              )}
            </dl>

            {entry.kind === 'ncbi' && (
              <p className="muted">Remote NCBI session — NCBI may expire it at any time.</p>
            )}
            {entry.kind === 'ncbi' && entry.query && (
              <details className="raw-details">
                <summary>Query</summary>
                <pre className="output-pre">{entry.query}</pre>
              </details>
            )}
            {entry.kind === 'local' && entry.summary.idsPreview.length > 0 && (
              <p className="muted">
                IDs: {entry.summary.idsPreview.join(', ')}
                {entry.summary.truncated ? '…' : ''}
              </p>
            )}

            <div className="action-row">
              {entry.kind === 'ncbi' ? (
                <>
                  <button type="button" className="btn btn-secondary" onClick={() => useSession(entry, 'summary')}>
                    Use in Summary
                  </button>
                  <button type="button" className="btn btn-secondary" onClick={() => useSession(entry, 'fetch')}>
                    Use in Fetch
                  </button>
                </>
              ) : (
                <>
                  <button type="button" className="btn btn-secondary" onClick={() => recall(entry)}>
                    Recall
                  </button>
                  {entry.rawRef && (
                    <button type="button" className="btn btn-secondary" onClick={() => void openRaw(entry)}>
                      View raw
                    </button>
                  )}
                </>
              )}
              <button type="button" className="btn btn-danger" onClick={() => setPendingDelete(entry)}>
                Delete
              </button>
            </div>
          </article>
        ))}
      </div>

      {pendingDelete && (
        <ConfirmDialog
          title="Delete history entry"
          message={`Delete "${pendingDelete.label}"? Its raw snapshot is removed as well. This cannot be undone.`}
          confirmLabel="Delete entry"
          onCancel={() => setPendingDelete(null)}
          onConfirm={() => void confirmDelete()}
        />
      )}

      {pendingClear && (
        <ConfirmDialog
          title="Clear local history"
          message="Remove all local history entries and their raw snapshots? NCBI sessions are not affected. This cannot be undone."
          confirmLabel="Clear local history"
          onCancel={() => setPendingClear(false)}
          onConfirm={() => void confirmClear()}
        />
      )}

      {exportText !== null && (
        <JsonDialog
          title="Export history"
          description="Local entries only (NCBI sessions and raw snapshots are excluded). Copy the JSON below to save it."
          mode="export"
          value={exportText}
          error={exportError}
          onCancel={() => setExportText(null)}
        />
      )}

      {importOpen && (
        <JsonDialog
          title="Import history"
          description="Paste a previously exported history document (schemaVersion 1). The document is validated before anything is stored."
          mode="import"
          value={importText}
          onChange={setImportText}
          error={importError}
          localError={importLocalError}
          busy={importBusy}
          confirmLabel={`Import (${importMode})`}
          extra={
            <label className="field" htmlFor="history-import-mode">
              <span className="field-label">Import mode</span>
              <select
                id="history-import-mode"
                className="field-select"
                value={importMode}
                onChange={(event) => setImportMode(event.target.value as 'merge' | 'replace')}
              >
                <option value="merge">Merge with existing entries</option>
                <option value="replace">Replace local entries</option>
              </select>
            </label>
          }
          onCancel={() => setImportOpen(false)}
          onConfirm={confirmImport}
        />
      )}
    </div>
  );
}
