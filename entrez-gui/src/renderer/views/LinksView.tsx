// src/renderer/views/LinksView.tsx
// Links (elink/elinks) view: dbfrom/dbto, relationship mode, IDs or NCBI
// history session, grouped linked-ID table with selection, available-target
// list, and follow-up summary/fetch of selected targets.

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type { LinkMode, LinksPayload, LinksResult } from '../../shared/domain';
import { LinksPayloadSchema } from '../../shared/schemas';
import { DATABASE_HINTS } from '../lib/databases';
import { truncationWarnings } from '../lib/format';
import { checkDb, firstSchemaIssue, normalizeDb } from '../lib/validation';
import { useCommandRun } from '../hooks/useCommandRun';
import { useIdsOrHistoryForm } from '../hooks/useIdsOrHistoryForm';
import { useUiStore } from '../stores/uiStore';
import { ErrorBanner } from '../components/ErrorBanner';
import { WarningsList } from '../components/WarningsList';
import { LoadingBlock } from '../components/LoadingBlock';
import { EmptyState } from '../components/EmptyState';
import { CommandMeta } from '../components/CommandMeta';
import { DataTableView } from '../components/DataTableView';
import { RawOutputDetails } from '../components/RawOutputDetails';
import { IdsOrHistoryFields } from '../components/IdsOrHistoryFields';

const LINK_MODES: readonly { value: LinkMode; label: string }[] = [
  { value: 'neighbors', label: 'Neighbors (related articles)' },
  { value: 'target', label: 'Target database' },
  { value: 'cited', label: 'Cited by' },
  { value: 'cites', label: 'Citations' },
  { value: 'available', label: 'Available link targets (elinks)' },
];

export function LinksView(): JSX.Element {
  const activeView = useUiStore((s) => s.activeView);
  const draft = useUiStore((s) => s.draft);
  const consumeDraft = useUiStore((s) => s.consumeDraft);
  const navigate = useUiStore((s) => s.navigate);
  const source = useIdsOrHistoryForm('links');

  const [db, setDb] = useState('pubmed');
  const [dbTouched, setDbTouched] = useState(false);
  const [mode, setMode] = useState<LinkMode>('neighbors');
  const [targetDb, setTargetDb] = useState('');
  const [targetTouched, setTargetTouched] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());

  const run = useCommandRun<LinksPayload, LinksResult>(window.entrezGui.links.run);
  const lastPayloadRef = useRef<LinksPayload | null>(null);

  const dbCheck = checkDb(db);
  const targetCheck = mode === 'target' ? checkDb(targetDb) : { ok: true, message: undefined };
  // Mode "available" (elinks) needs only the source database: no IDs, no
  // history session, and no target database. Every other mode requires a
  // resolvable source; target mode additionally requires a valid target db.
  const sourceRequired = mode !== 'available';
  const valid = dbCheck.ok && targetCheck.ok && (!sourceRequired || source.sourceValid);

  // Recall a draft (history replay or follow-up from search/summary).
  useEffect(() => {
    if (!draft || activeView !== 'links') return;
    if (draft.db) setDb(draft.db);
    if (draft.params && typeof draft.params.mode === 'string') {
      setMode(draft.params.mode as LinkMode);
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

  const selectedTargetIds = useMemo(() => {
    if (!data) return [];
    const ids: string[] = [];
    const seen = new Set<string>();
    for (const key of selected) {
      const [groupIndex, pairIndex] = key.split(':');
      const group = data.groups[Number(groupIndex)];
      const pair = group?.links[Number(pairIndex)];
      if (!pair) continue;
      for (const uid of pair.targetUids) {
        if (!seen.has(uid)) {
          seen.add(uid);
          ids.push(uid);
        }
      }
    }
    return ids;
  }, [data, selected]);

  function buildPayload(): LinksPayload | null {
    if (!valid) return null;
    let payload: LinksPayload;
    if (mode === 'available') {
      // Available-targets discovery takes only db; IDs/history are excluded.
      payload = { db: normalizeDb(db), mode: 'available' };
    } else {
      const resolved = source.resolve();
      if (!resolved) return null;
      payload = { db: normalizeDb(db), mode, ...resolved };
      if (mode === 'target') payload.targetDb = normalizeDb(targetDb);
    }
    const parsed = LinksPayloadSchema.safeParse(payload);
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
    setTargetTouched(true);
    if (sourceRequired) {
      source.markIdsTouched();
      source.markHistoryTouched();
    }
    const payload = buildPayload();
    if (!payload) return;
    lastPayloadRef.current = payload;
    void run.execute(payload);
  }

  function retry(): void {
    if (lastPayloadRef.current) void run.execute(lastPayloadRef.current);
  }

  function followUp(view: 'summary' | 'fetch'): void {
    navigate(view, { ids: selectedTargetIds, db: normalizeDb(db) });
  }

  const showEmpty = !run.loading && !run.error && !data;

  return (
    <div className="view-content">
      <h2>Links (elink / elinks)</h2>

      <form className="card form-grid" onSubmit={onSubmit} noValidate>
        <div className="form-row">
          <label className="field" htmlFor="links-db">
            <span className="field-label">Source database (dbfrom)</span>
            <input
              id="links-db"
              className="field-input"
              list="links-db-hints"
              value={db}
              aria-invalid={dbTouched && !dbCheck.ok}
              onChange={(event) => setDb(event.target.value)}
              onBlur={() => setDbTouched(true)}
            />
            <datalist id="links-db-hints">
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

          <label className="field" htmlFor="links-mode">
            <span className="field-label">Relationship</span>
            <select
              id="links-mode"
              className="field-select"
              value={mode}
              onChange={(event) => setMode(event.target.value as LinkMode)}
            >
              {LINK_MODES.map((entry) => (
                <option key={entry.value} value={entry.value}>
                  {entry.label}
                </option>
              ))}
            </select>
          </label>

          {mode === 'target' && (
            <label className="field" htmlFor="links-target">
              <span className="field-label">Target database (dbto)</span>
              <input
                id="links-target"
                className="field-input"
                list="links-target-hints"
                value={targetDb}
                aria-invalid={targetTouched && !targetCheck.ok}
                onChange={(event) => setTargetDb(event.target.value)}
                onBlur={() => setTargetTouched(true)}
              />
              <datalist id="links-target-hints">
                {DATABASE_HINTS.map((hint) => (
                  <option key={hint} value={hint} />
                ))}
              </datalist>
              {targetTouched && !targetCheck.ok && (
                <span className="field-error" role="alert">
                  {targetCheck.message ?? 'Target database is required.'}
                </span>
              )}
            </label>
          )}
        </div>

        {mode !== 'available' && <IdsOrHistoryFields idPrefix="links" form={source} />}

        {formError && (
          <p className="field-error" role="alert">
            {formError}
          </p>
        )}

        <div className="form-actions">
          <button type="submit" className="btn btn-primary" disabled={!valid || run.loading}>
            {run.loading ? 'Linking…' : 'Run links'}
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
        <LoadingBlock
          message={
            run.progress?.message ||
            (mode === 'available' ? 'Running elinks…' : 'Running elink…')
          }
          percent={run.progress?.percent}
        />
      )}
      {run.error && <ErrorBanner error={run.error} onRetry={retry} />}
      {showEmpty && <EmptyState message="Run a links query to see linked IDs here." />}

      {data && (
        <section className="card result-card" aria-label="Links result">
          <h3>Result</h3>
          <p className="result-count">
            {data.mode === 'available' ? (
              <>
                <strong>{data.availableTargets.length}</strong> available targets · mode available
              </>
            ) : (
              <>
                <strong>{data.groups.length}</strong> link groups · mode {data.mode}
              </>
            )}
          </p>

          <WarningsList warnings={[...data.warnings, ...truncationWarnings(data.raw)]} />
          <CommandMeta execution={data.execution} raw={data.raw} />

          {data.mode === 'available' ? (
            data.availableTargets.length === 0 && data.groups.length === 0 ? (
              <EmptyState message="No available link targets were returned." />
            ) : (
              <div className="available-targets">
                <h4>Available link targets for {db}</h4>
                <ul className="chip-list">
                  {data.availableTargets.map((target) => (
                    <li key={target} className="chip">
                      {target}
                    </li>
                  ))}
                </ul>
                <p className="muted">Discovered through elinks for this database.</p>
              </div>
            )
          ) : data.groups.length === 0 ? (
            <EmptyState message="No linked IDs were returned." />
          ) : (
            data.groups.map((group, groupIndex) => (
              <div className="link-group" key={`${group.sourceDb}-${group.targetDb}-${groupIndex}`}>
                <h4>
                  {group.sourceDb} → {group.targetDb}
                  <span className="badge"> {group.links.length} pairs</span>
                  {group.truncated && <span className="badge badge-warning"> truncated</span>}
                </h4>
                <DataTableView
                  caption={`Links from ${group.sourceDb} to ${group.targetDb}`}
                  columns={[
                    { key: 'source', header: 'Source UID' },
                    { key: 'targets', header: 'Linked UIDs' },
                  ]}
                  rows={group.links.map((pair) => ({
                    source: pair.sourceUid,
                    targets: pair.targetUids.join(', '),
                  }))}
                  rowKey={(_row, index) => `${groupIndex}:${index}`}
                  selection={{ selected, onToggle: toggleSelected, onSelectPage: selectPage }}
                />
              </div>
            ))
          )}

          <div className="action-row">
            <button
              type="button"
              className="btn btn-secondary"
              disabled={selectedTargetIds.length === 0}
              onClick={() => followUp('summary')}
            >
              Summarize selected targets ({selectedTargetIds.length})
            </button>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={selectedTargetIds.length === 0}
              onClick={() => followUp('fetch')}
            >
              Fetch selected targets ({selectedTargetIds.length})
            </button>
          </div>

          {data.mode !== 'available' && data.availableTargets.length > 0 && (
            <div className="available-targets">
              <h4>Available link targets for {db}</h4>
              <ul className="chip-list">
                {data.availableTargets.map((target) => (
                  <li key={target} className="chip">
                    {target}
                  </li>
                ))}
              </ul>
              <p className="muted">Discovered through elinks for this database.</p>
            </div>
          )}

          <RawOutputDetails raw={data.raw} />
        </section>
      )}
    </div>
  );
}
