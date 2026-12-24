// src/renderer/views/FreeCommandView.tsx
// Free Command / XML view: pipeline editor with presets, dry-run preview of
// exact argv stages, run/cancel, stdout/stderr/exit/duration reporting, and
// tree/table/raw output toggles. Prominently documents the allowlist-only,
// shell-free execution model.

import { useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import type {
  FreeCommandPreview,
  FreeCommandRunPayload,
  FreeCommandRunResult,
} from '../../shared/free-command';
import type { NormalizedError } from '../../shared/errors';
import type { NewLocalHistoryEntry } from '../../shared/history';
import { FreeCommandPreviewPayloadSchema, FreeCommandRunPayloadSchema } from '../../shared/schemas';
import { LIMITS } from '../../shared/limits';
import { truncationWarnings } from '../lib/format';
import { firstSchemaIssue } from '../lib/validation';
import { envelope } from '../lib/request';
import { useCommandRun } from '../hooks/useCommandRun';
import { useUiStore } from '../stores/uiStore';
import { ErrorBanner } from '../components/ErrorBanner';
import { WarningsList } from '../components/WarningsList';
import { LoadingBlock } from '../components/LoadingBlock';
import { EmptyState } from '../components/EmptyState';
import { CommandMeta } from '../components/CommandMeta';
import { ParserOutputPanel } from '../components/ParserOutputPanel';
import { ExportControls } from '../components/ExportControls';

import { PRESETS } from '../lib/freeCommandPresets';

function argvText(argv: string[]): string {
  return argv
    .map((token) => (/[\s|'"]/.test(token) ? `"${token.replace(/"/g, '\\"')}"` : token))
    .join(' ');
}

function PreviewPanel({ preview, showWarnings = true }: { preview: FreeCommandPreview; showWarnings?: boolean }): JSX.Element {
  return (
    <section className="card" aria-label="Command preview">
      <h3>Command preview</h3>
      <p className="muted">Exact argv per stage — this is what will execute (no shell involved).</p>
      <ol className="stage-list">
        {preview.stages.map((stage, index) => (
          <li key={`${stage.tool}-${index}`}>
            <span className="badge">Stage {index + 1}</span>
            <code className="stage-tool">{stage.tool}</code>
            {stage.displayPath && <span className="muted">{stage.displayPath}</span>}
            {stage.source && <span className="badge badge-info">{stage.source}</span>}
            <code className="stage-argv">{argvText(stage.argv)}</code>
          </li>
        ))}
      </ol>
      <div className="preview-display">
        <span className="field-label">Display string</span>
        <pre className="output-pre">{preview.display}</pre>
      </div>
      {showWarnings && <WarningsList warnings={preview.warnings} />}
    </section>
  );
}

export function FreeCommandView(): JSX.Element {
  const activeView = useUiStore((s) => s.activeView);
  const draft = useUiStore((s) => s.draft);
  const consumeDraft = useUiStore((s) => s.consumeDraft);
  const setNotice = useUiStore((s) => s.setNotice);

  const [text, setText] = useState(PRESETS[0].text);
  const [formError, setFormError] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ text: string; value: FreeCommandPreview } | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewError, setPreviewError] = useState<NormalizedError | null>(null);
  const [saving, setSaving] = useState(false);
  const lastPayloadRef = useRef<FreeCommandRunPayload | null>(null);

  const run = useCommandRun<FreeCommandRunPayload, FreeCommandRunResult>(window.entrezGui.free.run);

  // Recall a saved Free Command draft from local history.
  useEffect(() => {
    if (!draft || activeView !== 'free') return;
    if (draft.params && typeof draft.params.text === 'string') changeText(draft.params.text);
    consumeDraft();
  }, [draft, activeView, consumeDraft]);

  /** Replaces the pipeline text and drops the preview and preview error that belong to the old text. */
  function changeText(next: string): void {
    setText(next);
    setPreview(null);
    setPreviewError(null);
  }

  const textCheck = FreeCommandPreviewPayloadSchema.safeParse({ text });
  const valid = textCheck.success;

  async function runPreview(): Promise<void> {
    setFormError(null);
    setPreviewError(null);
    setPreview(null);
    const parsed = FreeCommandPreviewPayloadSchema.safeParse({ text });
    if (!parsed.success) {
      setFormError(firstSchemaIssue(parsed.error));
      return;
    }
    setPreviewBusy(true);
    try {
      const res = await window.entrezGui.free.preview(envelope({ text }));
      if (res.ok) setPreview({ text, value: res.data });
      else setPreviewError(res.error);
    } catch {
      setPreviewError({
        code: 'INTERNAL_ERROR',
        message: 'The preview request failed unexpectedly.',
        stage: 'unknown',
        retryable: false,
        correlationId: 'free-preview-failure',
      });
    } finally {
      setPreviewBusy(false);
    }
  }

  function onSubmit(event: FormEvent): void {
    event.preventDefault();
    const parsed = FreeCommandRunPayloadSchema.safeParse({ text });
    if (!parsed.success) {
      setFormError(firstSchemaIssue(parsed.error));
      return;
    }
    setFormError(null);
    setPreviewError(null);
    lastPayloadRef.current = parsed.data;
    void run.execute(parsed.data);
  }

  function retry(): void {
    setPreviewError(null);
    if (lastPayloadRef.current) void run.execute(lastPayloadRef.current);
  }

  function dbFromPreview(previewToSave: FreeCommandPreview): string {
    for (const stage of previewToSave.stages) {
      const dbIndex = stage.argv.indexOf('-db');
      if (dbIndex >= 0 && dbIndex + 1 < stage.argv.length) {
        const candidate = stage.argv[dbIndex + 1].trim().toLowerCase();
        if (/^[a-z][a-z0-9_.-]{1,31}$/.test(candidate)) return candidate;
      }
    }
    return 'edirect';
  }

  function saveToHistory(): void {
    if (!executed) return;
    const firstTool = executed.preview.stages[0]?.tool ?? 'command';
    const entry: NewLocalHistoryEntry = {
      kind: 'local',
      operation: 'free',
      label: `Pipeline: ${firstTool}…`.slice(0, 120),
      db: dbFromPreview(executed.preview),
      request: {
        operation: 'free',
        db: dbFromPreview(executed.preview),
        summary: text.slice(0, 512),
        params: { text },
      },
      summary: {
        count: executed.parser.recordCount,
        idsPreview: [],
        truncated: false,
      },
    };
    setSaving(true);
    void (async () => {
      try {
        const res = await window.entrezGui.history.save(envelope({ entry }));
        if (res.ok) setNotice('Pipeline saved to local history.');
        else setNotice(`Could not save to history: ${res.error.message}`);
      } catch {
        setNotice('Could not save to history.');
      } finally {
        setSaving(false);
      }
    })();
  }

  const result = run.data;
  const executed = result && result.dryRun === false ? result : null;
  const showEmpty = !run.loading && !run.error && !result;

  return (
    <div className="view-content">
      <h2>Free Command / XML</h2>

      <div className="banner banner-info safety-note" role="note">
        <strong>Safety:</strong> only allowlisted Entrez Direct pipelines are accepted — the seven EDirect
        tools (<code>esearch esummary efetch elink epost einfo xtract</code>). Shell syntax such as{' '}
        <code>&amp;&amp;</code>, <code>||</code>, redirection, substitution, globs, and unquoted
        metacharacters is rejected with a positional error. Commands run as argument arrays without a shell.
      </div>

      <form className="card form-grid" onSubmit={onSubmit} noValidate>
        <label className="field" htmlFor="free-preset">
          <span className="field-label">Preset</span>
          <select
            id="free-preset"
            className="field-select"
            defaultValue=""
            onChange={(event) => {
              const preset = PRESETS.find((entry) => entry.id === event.target.value);
              if (preset) changeText(preset.text);
            }}
          >
            <option value="">Choose a preset…</option>
            {PRESETS.map((preset) => (
              <option key={preset.id} value={preset.id}>
                {preset.label}
              </option>
            ))}
          </select>
        </label>

        <label className="field" htmlFor="free-text">
          <span className="field-label">Pipeline</span>
          <textarea
            id="free-text"
            className="field-textarea code-area"
            rows={4}
            spellCheck={false}
            value={text}
            aria-describedby="free-text-hint"
            aria-invalid={!valid}
            onChange={(event) => changeText(event.target.value)}
          />
          <span className="field-hint" id="free-text-hint">
            {text.length} / {LIMITS.MAX_FREE_COMMAND_CHARS} characters · pipe-separated stages, maximum{' '}
            {LIMITS.MAX_FREE_STAGES}
          </span>
          {!valid && textCheck.success === false && (
            <span className="field-error" role="alert">
              {firstSchemaIssue(textCheck.error)}
            </span>
          )}
        </label>

        <p className="field-hint" id="free-timeout-hint">
          A broad search downloads its whole ID list before the next stage starts and can reach the timeout.
          Narrow it, for example with a date range, and limit the records with -start and -stop.
        </p>

        {formError && (
          <p className="field-error" role="alert">
            {formError}
          </p>
        )}

        <div className="form-actions">
          <button
            type="button"
            className="btn btn-secondary"
            disabled={!valid || previewBusy || run.loading}
            onClick={() => void runPreview()}
          >
            {previewBusy ? 'Previewing…' : 'Preview (dry run)'}
          </button>
          <button type="submit" className="btn btn-primary" disabled={!valid || run.loading}>
            {run.loading ? 'Running…' : 'Run pipeline'}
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

      {previewBusy && <LoadingBlock message="Building preview (no processes are spawned)…" />}
      {previewError && <ErrorBanner error={previewError} />}
      {preview && preview.text === text && !result && <PreviewPanel preview={preview.value} />}

      {run.loading && (
        <LoadingBlock message={run.progress?.message || 'Running pipeline…'} percent={run.progress?.percent} />
      )}
      {run.error && <ErrorBanner error={run.error} onRetry={retry} />}
      {showEmpty && !(preview && preview.text === text) && (
        <EmptyState message="Write a pipeline or pick a preset, preview it, then run it." />
      )}

      {result && result.dryRun && (
        <section className="card" aria-label="Dry run result">
          <h3>Dry run complete</h3>
          <p className="success-note" role="status">
            The pipeline parsed successfully. No process was spawned.
          </p>
          <WarningsList warnings={[...result.warnings, ...result.preview.warnings]} />
          <PreviewPanel preview={result.preview} showWarnings={false} />
        </section>
      )}

      {executed && (
        <section className="card result-card" aria-label="Pipeline result">
          <h3>Result</h3>
          <WarningsList
            warnings={[...executed.warnings, ...executed.preview.warnings, ...truncationWarnings(executed.raw)]}
          />
          <CommandMeta execution={executed.execution} raw={executed.raw} />
          <PreviewPanel preview={executed.preview} showWarnings={false} />
          <ParserOutputPanel parser={executed.parser} raw={executed.raw} />
          <div className="action-row">
            <button
              type="button"
              className="btn btn-secondary"
              disabled={saving}
              onClick={saveToHistory}
            >
              {saving ? 'Saving…' : 'Save command to history'}
            </button>
          </div>
          <ExportControls resultId={executed.requestId} defaultFilename="entrez-free-command" />
        </section>
      )}
    </div>
  );
}
