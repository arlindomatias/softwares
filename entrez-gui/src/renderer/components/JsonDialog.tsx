// src/renderer/components/JsonDialog.tsx
// Modal dialog used for settings/history document export and import. In
// export mode the JSON is read-only (copy it out manually); in import mode
// the user pastes a document. Backend and local parse errors are shown
// without discarding the pasted text.

import { useEffect, useId, useRef, type ReactNode } from 'react';
import type { NormalizedError } from '../../shared/errors';
import { ErrorBanner } from './ErrorBanner';
import { CopyButton } from './CopyButton';

interface JsonDialogProps {
  title: string;
  description: string;
  mode: 'export' | 'import';
  value: string;
  onChange?: (value: string) => void;
  error?: NormalizedError | null;
  localError?: string | null;
  busy?: boolean;
  confirmLabel?: string;
  extra?: ReactNode;
  onConfirm?: () => void;
  onCancel: () => void;
}

export function JsonDialog({
  title,
  description,
  mode,
  value,
  onChange,
  error,
  localError,
  busy = false,
  confirmLabel,
  extra,
  onConfirm,
  onCancel,
}: JsonDialogProps): JSX.Element {
  const titleId = useId();
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    textareaRef.current?.focus();
    const onKeyDown = (event: KeyboardEvent): void => {
      if (event.key === 'Escape') onCancel();
    };
    document.addEventListener('keydown', onKeyDown);
    return () => document.removeEventListener('keydown', onKeyDown);
  }, [onCancel]);

  return (
    <div className="dialog-overlay">
      <div className="dialog dialog-wide" role="dialog" aria-modal="true" aria-labelledby={titleId}>
        <h2 className="dialog-title" id={titleId}>
          {title}
        </h2>
        <p>{description}</p>
        <textarea
          ref={textareaRef}
          className="field-textarea code-area"
          aria-label={`${title} content`}
          readOnly={mode === 'export'}
          value={value}
          rows={12}
          onChange={(event) => onChange?.(event.target.value)}
        />
        {extra}
        {localError && (
          <p className="field-error" role="alert">
            {localError}
          </p>
        )}
        {error && <ErrorBanner error={error} />}
        <div className="dialog-actions">
          {mode === 'export' ? (
            <>
              <CopyButton text={value} label="Copy JSON" />
              <button type="button" className="btn btn-secondary" onClick={onCancel}>
                Close
              </button>
            </>
          ) : (
            <>
              <button type="button" className="btn btn-secondary" onClick={onCancel}>
                Cancel
              </button>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy || !onConfirm}
                onClick={onConfirm}
              >
                {busy ? 'Working…' : (confirmLabel ?? 'Import')}
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
