// src/renderer/components/ExportControls.tsx
// Export initiation for a command result. The native save dialog and file
// write happen in main via export:save; the renderer only sends the result
// reference, format, and a sanitized base filename.

import { useState } from 'react';
import type { ExportFormat, ExportResult } from '../../shared/export';
import type { NormalizedError } from '../../shared/errors';
import { envelope } from '../lib/request';
import { ErrorBanner } from './ErrorBanner';

const EXPORT_FORMATS: readonly ExportFormat[] = ['txt', 'xml', 'csv', 'tsv', 'json'];

interface ExportControlsProps {
  resultId: string;
  defaultFilename: string;
}

export function ExportControls({ resultId, defaultFilename }: ExportControlsProps): JSX.Element {
  const [format, setFormat] = useState<ExportFormat>('txt');
  const [includeStderr, setIncludeStderr] = useState(false);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<ExportResult | null>(null);
  const [cancelled, setCancelled] = useState(false);
  const [error, setError] = useState<NormalizedError | null>(null);

  async function save(): Promise<void> {
    setBusy(true);
    setSaved(null);
    setCancelled(false);
    setError(null);
    const res = await window.entrezGui.export.save(
      envelope({
        source: { kind: 'result', resultId },
        format,
        defaultFilename,
        includeStderr,
      }),
    );
    setBusy(false);
    if (res.ok) {
      setSaved(res.data);
      return;
    }
    if (res.error.code === 'EXPORT_CANCELLED') {
      setCancelled(true);
      return;
    }
    setError(res.error);
  }

  return (
    <div className="export-controls">
      <h3>Export result</h3>
      <div className="form-row">
        <label className="field">
          <span className="field-label">Format</span>
          <select
            className="field-select"
            value={format}
            onChange={(event) => setFormat(event.target.value as ExportFormat)}
          >
            {EXPORT_FORMATS.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
        <label className="checkbox-field">
          <input
            type="checkbox"
            checked={includeStderr}
            onChange={(event) => setIncludeStderr(event.target.checked)}
          />
          <span>Include stderr</span>
        </label>
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => void save()}>
          {busy ? 'Saving…' : 'Save export…'}
        </button>
      </div>
      {saved && (
        <p className="success-note" role="status">
          Saved {saved.bytesWritten} bytes to {saved.path}
        </p>
      )}
      {cancelled && (
        <p className="muted" role="status">
          Export cancelled.
        </p>
      )}
      {error && <ErrorBanner error={error} />}
    </div>
  );
}
