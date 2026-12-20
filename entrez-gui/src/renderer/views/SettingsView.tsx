// src/renderer/views/SettingsView.tsx
// Settings & Diagnostics view: Entrez Direct binary discovery inputs,
// execution limits, theme/default format, masked secret inputs (values are
// never redisplayed after saving), an eight-tool diagnostics report with
// redacted paths, and settings save/reset/import/export.

import { useEffect, useState } from 'react';
import type { AppSettings, DiagnosticsReport, FetchFormat, SecretsSetPayload, ThemeMode } from '../../shared/app';
import type { NormalizedError } from '../../shared/errors';
import type { SettingsExportDocumentV1 } from '../../shared/export';
import {
  SecretsSetPayloadSchema,
  SettingsExportDocumentV1Schema,
  SettingsUpdatePayloadSchema,
} from '../../shared/schemas';
import { LIMITS } from '../../shared/limits';
import { checkInt, checkPath, firstSchemaIssue } from '../lib/validation';
import { envelope } from '../lib/request';
import { useSettingsStore } from '../stores/settingsStore';
import { useUiStore } from '../stores/uiStore';
import { ErrorBanner } from '../components/ErrorBanner';
import { LoadingBlock } from '../components/LoadingBlock';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { JsonDialog } from '../components/JsonDialog';

interface SettingsForm {
  binaryPath: string;
  binaryDirectory: string;
  allowWindowsScriptWrappers: boolean;
  timeoutMs: string;
  stdoutLimitBytes: string;
  stderrLimitBytes: string;
  maxRows: string;
  defaultFetchFormat: FetchFormat;
  theme: ThemeMode;
}

function fromSettings(settings: AppSettings): SettingsForm {
  return {
    binaryPath: settings.binaryPath ?? '',
    binaryDirectory: settings.binaryDirectory ?? '',
    allowWindowsScriptWrappers: settings.allowWindowsScriptWrappers,
    timeoutMs: String(settings.timeoutMs),
    stdoutLimitBytes: String(settings.stdoutLimitBytes),
    stderrLimitBytes: String(settings.stderrLimitBytes),
    maxRows: String(settings.maxRows),
    defaultFetchFormat: settings.defaultFetchFormat,
    theme: settings.theme,
  };
}

function bridgeFailure(correlationId: string, message: string): NormalizedError {
  return {
    code: 'INTERNAL_ERROR',
    message,
    stage: 'unknown',
    retryable: false,
    correlationId,
  };
}

export function SettingsView(): JSX.Element {
  const settings = useSettingsStore((s) => s.settings);
  const secretStatus = useSettingsStore((s) => s.secretStatus);
  const loading = useSettingsStore((s) => s.loading);
  const storeError = useSettingsStore((s) => s.error);
  const load = useSettingsStore((s) => s.load);
  const applySettings = useSettingsStore((s) => s.applySettings);
  const applySecretStatus = useSettingsStore((s) => s.applySecretStatus);
  const setNotice = useUiStore((s) => s.setNotice);

  const [form, setForm] = useState<SettingsForm | null>(null);
  const [touched, setTouched] = useState<Record<string, boolean>>({});
  const [savingSettings, setSavingSettings] = useState(false);
  const [saveError, setSaveError] = useState<NormalizedError | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const [apiKey, setApiKey] = useState('');
  const [email, setEmail] = useState('');
  const [secretsBusy, setSecretsBusy] = useState(false);
  const [secretsError, setSecretsError] = useState<NormalizedError | null>(null);
  const [secretsLocalError, setSecretsLocalError] = useState<string | null>(null);
  const [confirmClearSecrets, setConfirmClearSecrets] = useState(false);

  const [confirmReset, setConfirmReset] = useState(false);
  const [exportText, setExportText] = useState<string | null>(null);
  const [exportError, setExportError] = useState<NormalizedError | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [importText, setImportText] = useState('');
  const [importError, setImportError] = useState<NormalizedError | null>(null);
  const [importLocalError, setImportLocalError] = useState<string | null>(null);
  const [importBusy, setImportBusy] = useState(false);

  const [report, setReport] = useState<DiagnosticsReport | null>(null);
  const [diagBusy, setDiagBusy] = useState(false);
  const [diagError, setDiagError] = useState<NormalizedError | null>(null);

  // Load settings and the (value-less) secret status once on mount.
  useEffect(() => {
    void load();
    void (async () => {
      try {
        const res = await window.entrezGui.secrets.status(envelope({}));
        if (res.ok) applySecretStatus(res.data);
      } catch {
        // Status unavailable: presence badges stay in their unknown state.
      }
    })();
  }, [load, applySecretStatus]);

  useEffect(() => {
    if (settings && !form) setForm(fromSettings(settings));
  }, [settings, form]);

  const pathCheck = form
    ? checkPath(form.binaryPath, 'Binary path').ok && checkPath(form.binaryDirectory, 'Binary directory').ok
    : false;
  const timeoutCheck = form ? checkInt(form.timeoutMs, LIMITS.MIN_TIMEOUT_MS, LIMITS.MAX_TIMEOUT_MS, 'Timeout', true) : null;
  const stdoutCheck = form
    ? checkInt(form.stdoutLimitBytes, LIMITS.MIN_STDOUT_LIMIT_BYTES, LIMITS.MAX_STDOUT_LIMIT_BYTES, 'stdout limit', true)
    : null;
  const stderrCheck = form
    ? checkInt(form.stderrLimitBytes, LIMITS.MIN_STDERR_LIMIT_BYTES, LIMITS.MAX_STDERR_LIMIT_BYTES, 'stderr limit', true)
    : null;
  const maxRowsCheck = form
    ? checkInt(form.maxRows, LIMITS.MIN_MAX_ROWS, LIMITS.MAX_MAX_ROWS, 'Max rows', true)
    : null;

  const valid =
    form !== null &&
    pathCheck &&
    (timeoutCheck?.ok ?? false) &&
    (stdoutCheck?.ok ?? false) &&
    (stderrCheck?.ok ?? false) &&
    (maxRowsCheck?.ok ?? false);

  function markAllTouched(): void {
    setTouched({
      binaryPath: true,
      binaryDirectory: true,
      timeoutMs: true,
      stdoutLimitBytes: true,
      stderrLimitBytes: true,
      maxRows: true,
    });
  }

  function showError(check: { ok: boolean; message?: string } | null, key: string): JSX.Element | null {
    if (!check || check.ok || !touched[key]) return null;
    return (
      <span className="field-error" role="alert">
        {check.message}
      </span>
    );
  }

  function saveSettings(): void {
    markAllTouched();
    if (!form || !valid) return;
    const payload = {
      binaryPath: form.binaryPath.trim() || null,
      binaryDirectory: form.binaryDirectory.trim() || null,
      allowWindowsScriptWrappers: form.allowWindowsScriptWrappers,
      timeoutMs: Number(form.timeoutMs.trim()),
      stdoutLimitBytes: Number(form.stdoutLimitBytes.trim()),
      stderrLimitBytes: Number(form.stderrLimitBytes.trim()),
      maxRows: Number(form.maxRows.trim()),
      defaultFetchFormat: form.defaultFetchFormat,
      theme: form.theme,
    };
    const parsed = SettingsUpdatePayloadSchema.safeParse(payload);
    if (!parsed.success) {
      setFormError(firstSchemaIssue(parsed.error));
      return;
    }
    setFormError(null);
    setSaveError(null);
    setSavingSettings(true);
    void (async () => {
      try {
        const res = await window.entrezGui.settings.update(envelope(parsed.data));
        if (res.ok) {
          applySettings(res.data);
          setForm(fromSettings(res.data));
          setNotice('Settings saved.');
        } else {
          setSaveError(res.error);
        }
      } catch {
        setSaveError(bridgeFailure('settings-update-failure', 'Saving settings failed unexpectedly.'));
      } finally {
        setSavingSettings(false);
      }
    })();
  }

  function resetSettings(): void {
    setSaveError(null);
    void (async () => {
      try {
        const res = await window.entrezGui.settings.reset(envelope({}));
        if (res.ok) {
          applySettings(res.data);
          setForm(fromSettings(res.data));
          setTouched({});
          setConfirmReset(false);
          setNotice('Settings reset to defaults.');
        } else {
          setSaveError(res.error);
          setConfirmReset(false);
        }
      } catch {
        setSaveError(bridgeFailure('settings-reset-failure', 'Resetting settings failed unexpectedly.'));
        setConfirmReset(false);
      }
    })();
  }

  async function saveSecrets(): Promise<void> {
    const payload: SecretsSetPayload = {};
    if (apiKey) payload.apiKey = apiKey;
    if (email) payload.email = email;
    if (!apiKey && !email) {
      setSecretsLocalError('Enter an API key or an email address to save.');
      return;
    }
    const parsed = SecretsSetPayloadSchema.safeParse(payload);
    if (!parsed.success) {
      setSecretsLocalError(firstSchemaIssue(parsed.error));
      return;
    }
    setSecretsLocalError(null);
    setSecretsError(null);
    setSecretsBusy(true);
    try {
      const res = await window.entrezGui.secrets.set(envelope(parsed.data));
      if (res.ok) {
        applySecretStatus(res.data);
        // Values are never kept or redisplayed after a successful save.
        setApiKey('');
        setEmail('');
        setNotice('Secrets saved.');
      } else {
        setSecretsError(res.error);
      }
    } catch {
      setSecretsError(bridgeFailure('secrets-set-failure', 'Saving secrets failed unexpectedly.'));
    } finally {
      setSecretsBusy(false);
    }
  }

  function clearSecrets(): void {
    void (async () => {
      try {
        const res = await window.entrezGui.secrets.clear(envelope({}));
        if (res.ok) {
          applySecretStatus(res.data);
          setNotice('Secrets cleared.');
        } else {
          setSecretsError(res.error);
        }
      } catch {
        setSecretsError(bridgeFailure('secrets-clear-failure', 'Clearing secrets failed unexpectedly.'));
      } finally {
        setConfirmClearSecrets(false);
      }
    })();
  }

  function runDiagnostics(): void {
    setDiagError(null);
    setDiagBusy(true);
    void (async () => {
      try {
        const res = await window.entrezGui.diagnostics.run(envelope({}));
        if (res.ok) setReport(res.data);
        else setDiagError(res.error);
      } catch {
        setDiagError(bridgeFailure('diagnostics-failure', 'Diagnostics failed unexpectedly.'));
      } finally {
        setDiagBusy(false);
      }
    })();
  }

  function exportDocument(): void {
    setExportError(null);
    void (async () => {
      try {
        const res = await window.entrezGui.settings.exportDocument(envelope({}));
        if (res.ok) setExportText(JSON.stringify(res.data, null, 2));
        else setExportError(res.error);
      } catch {
        setExportError(bridgeFailure('settings-export-failure', 'Export failed unexpectedly.'));
      }
    })();
  }

  function importDocument(): void {
    setImportLocalError(null);
    setImportError(null);
    let document: SettingsExportDocumentV1;
    try {
      const parsed: unknown = JSON.parse(importText);
      if (!SettingsExportDocumentV1Schema.safeParse(parsed).success) {
        setImportLocalError('The text is not a valid settings export document (schemaVersion 1 required).');
        return;
      }
      document = parsed as SettingsExportDocumentV1;
    } catch {
      setImportLocalError('The text is not valid JSON.');
      return;
    }
    setImportBusy(true);
    void (async () => {
      try {
        const res = await window.entrezGui.settings.importDocument(envelope({ document }));
        if (res.ok) {
          applySettings(res.data);
          setForm(fromSettings(res.data));
          setImportOpen(false);
          setImportText('');
          setNotice('Settings imported.');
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
      <h2>Settings &amp; Diagnostics</h2>

      {loading && !form && <LoadingBlock message="Loading settings…" />}
      {storeError && <ErrorBanner error={storeError} onRetry={() => void load()} />}
      {saveError && <ErrorBanner error={saveError} />}

      <section className="card" aria-label="Entrez Direct binaries">
        <h3>Entrez Direct binaries</h3>
        <div className="form-grid">
          <label className="field" htmlFor="settings-binary-path">
            <span className="field-label">Binary path (exact file)</span>
            <input
              id="settings-binary-path"
              className="field-input"
              spellCheck={false}
              value={form?.binaryPath ?? ''}
              disabled={!form}
              aria-invalid={Boolean(touched.binaryPath && form && !checkPath(form.binaryPath, 'Binary path').ok)}
              onChange={(event) => form && setForm({ ...form, binaryPath: event.target.value })}
              onBlur={() => setTouched((prev) => ({ ...prev, binaryPath: true }))}
            />
            <span className="field-hint">
              Optional. When set, discovery fails closed if this exact file is unusable — no silent fallback.
            </span>
            {form && showError(checkPath(form.binaryPath, 'Binary path'), 'binaryPath')}
          </label>

          <label className="field" htmlFor="settings-binary-dir">
            <span className="field-label">Binary directory</span>
            <input
              id="settings-binary-dir"
              className="field-input"
              spellCheck={false}
              value={form?.binaryDirectory ?? ''}
              disabled={!form}
              onChange={(event) => form && setForm({ ...form, binaryDirectory: event.target.value })}
              onBlur={() => setTouched((prev) => ({ ...prev, binaryDirectory: true }))}
            />
            <span className="field-hint">
              Optional directory containing the EDirect tools, including nquire (checked before EDIRECT_HOME and PATH).
            </span>
            {form && showError(checkPath(form.binaryDirectory, 'Binary directory'), 'binaryDirectory')}
          </label>

          <label className="checkbox-field">
            <input
              type="checkbox"
              disabled={!form}
              checked={form?.allowWindowsScriptWrappers ?? true}
              onChange={(event) => form && setForm({ ...form, allowWindowsScriptWrappers: event.target.checked })}
            />
            <span>Allow Windows .cmd/.bat script wrappers (the .exe candidate is always preferred)</span>
          </label>
        </div>
      </section>

      <section className="card" aria-label="Limits and defaults">
        <h3>Limits and defaults</h3>
        <div className="form-row">
          <label className="field" htmlFor="settings-timeout">
            <span className="field-label">Timeout (ms)</span>
            <input
              id="settings-timeout"
              className="field-input"
              inputMode="numeric"
              value={form?.timeoutMs ?? ''}
              disabled={!form}
              onChange={(event) => form && setForm({ ...form, timeoutMs: event.target.value })}
              onBlur={() => setTouched((prev) => ({ ...prev, timeoutMs: true }))}
            />
            <span className="field-hint">
              {LIMITS.MIN_TIMEOUT_MS}–{LIMITS.MAX_TIMEOUT_MS}
            </span>
            {showError(timeoutCheck, 'timeoutMs')}
          </label>

          <label className="field" htmlFor="settings-stdout">
            <span className="field-label">stdout limit (bytes)</span>
            <input
              id="settings-stdout"
              className="field-input"
              inputMode="numeric"
              value={form?.stdoutLimitBytes ?? ''}
              disabled={!form}
              onChange={(event) => form && setForm({ ...form, stdoutLimitBytes: event.target.value })}
              onBlur={() => setTouched((prev) => ({ ...prev, stdoutLimitBytes: true }))}
            />
            {showError(stdoutCheck, 'stdoutLimitBytes')}
          </label>

          <label className="field" htmlFor="settings-stderr">
            <span className="field-label">stderr limit (bytes)</span>
            <input
              id="settings-stderr"
              className="field-input"
              inputMode="numeric"
              value={form?.stderrLimitBytes ?? ''}
              disabled={!form}
              onChange={(event) => form && setForm({ ...form, stderrLimitBytes: event.target.value })}
              onBlur={() => setTouched((prev) => ({ ...prev, stderrLimitBytes: true }))}
            />
            {showError(stderrCheck, 'stderrLimitBytes')}
          </label>

          <label className="field" htmlFor="settings-max-rows">
            <span className="field-label">Max table rows</span>
            <input
              id="settings-max-rows"
              className="field-input"
              inputMode="numeric"
              value={form?.maxRows ?? ''}
              disabled={!form}
              onChange={(event) => form && setForm({ ...form, maxRows: event.target.value })}
              onBlur={() => setTouched((prev) => ({ ...prev, maxRows: true }))}
            />
            <span className="field-hint">
              {LIMITS.MIN_MAX_ROWS}–{LIMITS.MAX_MAX_ROWS}
            </span>
            {showError(maxRowsCheck, 'maxRows')}
          </label>
        </div>

        <div className="form-row">
          <label className="field" htmlFor="settings-fetch-format">
            <span className="field-label">Default fetch format</span>
            <select
              id="settings-fetch-format"
              className="field-select"
              disabled={!form}
              value={form?.defaultFetchFormat ?? 'xml'}
              onChange={(event) => form && setForm({ ...form, defaultFetchFormat: event.target.value as FetchFormat })}
            >
              {(['xml', 'fasta', 'gb', 'docsum', 'medline', 'pubmed', 'text', 'native'] as const).map((value) => (
                <option key={value} value={value}>
                  {value}
                </option>
              ))}
            </select>
          </label>

          <label className="field" htmlFor="settings-theme">
            <span className="field-label">Theme</span>
            <select
              id="settings-theme"
              className="field-select"
              disabled={!form}
              value={form?.theme ?? 'system'}
              onChange={(event) => form && setForm({ ...form, theme: event.target.value as ThemeMode })}
            >
              <option value="system">Follow system</option>
              <option value="light">Light</option>
              <option value="dark">Dark</option>
            </select>
          </label>
        </div>

        {formError && (
          <p className="field-error" role="alert">
            {formError}
          </p>
        )}

        <div className="action-row">
          <button type="button" className="btn btn-primary" disabled={!valid || savingSettings} onClick={saveSettings}>
            {savingSettings ? 'Saving…' : 'Save settings'}
          </button>
          <button type="button" className="btn btn-secondary" disabled={!form} onClick={() => setConfirmReset(true)}>
            Reset to defaults…
          </button>
          <button type="button" className="btn btn-secondary" onClick={exportDocument}>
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
        </div>
      </section>

      <section className="card" aria-label="Secrets">
        <h3>NCBI API key and email (optional)</h3>
        <p className="muted">
          Secrets are encrypted in the main process and injected only into child-process environments. They are
          never displayed after saving, never logged, and never included in exports.
        </p>

        <div className="badge-row" role="status">
          <span className={`badge${secretStatus?.apiKeyPresent ? ' badge-success' : ''}`}>
            API key: {secretStatus?.apiKeyPresent ? 'saved' : 'not set'}
          </span>
          <span className={`badge${secretStatus?.emailPresent ? ' badge-success' : ''}`}>
            Email: {secretStatus?.emailPresent ? 'saved' : 'not set'}
          </span>
          {secretStatus && (
            <span className="badge badge-info">
              Storage: {secretStatus.backend}
              {secretStatus.persisted ? ' (persisted)' : ' (session only)'}
            </span>
          )}
        </div>

        <div className="form-row">
          <label className="field" htmlFor="settings-api-key">
            <span className="field-label">API key</span>
            <input
              id="settings-api-key"
              className="field-input"
              type="password"
              autoComplete="off"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
            />
          </label>

          <label className="field" htmlFor="settings-email">
            <span className="field-label">Email</span>
            <input
              id="settings-email"
              className="field-input"
              type="password"
              autoComplete="off"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>
        </div>

        {secretsLocalError && (
          <p className="field-error" role="alert">
            {secretsLocalError}
          </p>
        )}
        {secretsError && <ErrorBanner error={secretsError} />}

        <div className="action-row">
          <button
            type="button"
            className="btn btn-primary"
            disabled={secretsBusy}
            onClick={() => void saveSecrets()}
          >
            {secretsBusy ? 'Saving…' : 'Save secrets'}
          </button>
          <button
            type="button"
            className="btn btn-danger"
            disabled={!secretStatus?.apiKeyPresent && !secretStatus?.emailPresent}
            onClick={() => setConfirmClearSecrets(true)}
          >
            Clear secrets…
          </button>
        </div>
      </section>

      <section className="card" aria-label="Diagnostics">
        <h3>Diagnostics</h3>
        <p className="muted">
          Runs a discovery check for all eight tools (the seven Free Command tools and nquire, which Search uses). Display paths are redacted; no environment dump or secret
          value is included.
        </p>
        <div className="action-row">
          <button type="button" className="btn btn-primary" disabled={diagBusy} onClick={runDiagnostics}>
            {diagBusy ? 'Running…' : 'Run diagnostics'}
          </button>
        </div>
        {diagError && <ErrorBanner error={diagError} />}

        {report && (
          <div className="diagnostics-report">
            <dl className="meta-grid">
              <div className="meta-item">
                <dt>Platform</dt>
                <dd>{report.platform}</dd>
              </div>
              <div className="meta-item">
                <dt>EDIRECT_HOME</dt>
                <dd className="mono">{report.edirectHomeDisplay ?? 'not set'}</dd>
              </div>
              <div className="meta-item">
                <dt>PATH directories</dt>
                <dd>{report.pathDirectoryCount}</dd>
              </div>
              <div className="meta-item">
                <dt>Secrets</dt>
                <dd>
                  {report.secrets.apiKeyPresent ? 'API key saved' : 'no API key'} ·{' '}
                  {report.secrets.emailPresent ? 'email saved' : 'no email'}
                </dd>
              </div>
            </dl>

            <div className="table-wrap">
              <table className="data-table">
                <caption className="table-caption">Discovered binaries</caption>
                <thead>
                  <tr>
                    <th scope="col">Tool</th>
                    <th scope="col">Path</th>
                    <th scope="col">Source</th>
                    <th scope="col">Kind</th>
                    <th scope="col">Usable</th>
                    <th scope="col">Version hint</th>
                  </tr>
                </thead>
                <tbody>
                  {report.binaries.map((binary) => (
                    <tr key={binary.tool}>
                      <td>{binary.tool}</td>
                      <td className="mono">{binary.path}</td>
                      <td>{binary.source}</td>
                      <td>{binary.kind}</td>
                      <td>{binary.usable ? 'yes' : 'no'}</td>
                      <td>{binary.versionHint ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {report.issues.length > 0 ? (
              <div className="banner banner-warning" role="status">
                <strong>Issues ({report.issues.length})</strong>
                <ul className="warning-list">
                  {report.issues.map((issue) => (
                    <li key={`${issue.code}-${issue.message}`}>
                      <span className="banner-code">{issue.code}</span> {issue.message} — {issue.hint}
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <p className="success-note" role="status">
                No issues found.
              </p>
            )}
          </div>
        )}
      </section>

      {confirmReset && (
        <ConfirmDialog
          title="Reset settings"
          message="Restore every setting to its default value? Secrets are not affected. This cannot be undone."
          confirmLabel="Reset settings"
          onCancel={() => setConfirmReset(false)}
          onConfirm={resetSettings}
        />
      )}

      {confirmClearSecrets && (
        <ConfirmDialog
          title="Clear secrets"
          message="Remove the stored API key and email? Commands will run without NCBI credentials until you save them again."
          confirmLabel="Clear secrets"
          onCancel={() => setConfirmClearSecrets(false)}
          onConfirm={clearSecrets}
        />
      )}

      {exportText !== null && (
        <JsonDialog
          title="Export settings"
          description="Secrets are excluded from this document. Copy the JSON below to save it."
          mode="export"
          value={exportText}
          error={exportError}
          onCancel={() => setExportText(null)}
        />
      )}

      {importOpen && (
        <JsonDialog
          title="Import settings"
          description="Paste a previously exported settings document (schemaVersion 1). Secrets are never imported."
          mode="import"
          value={importText}
          onChange={setImportText}
          error={importError}
          localError={importLocalError}
          busy={importBusy}
          confirmLabel="Import settings"
          onCancel={() => setImportOpen(false)}
          onConfirm={importDocument}
        />
      )}
    </div>
  );
}
