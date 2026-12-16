// src/renderer/components/ErrorBanner.tsx
// Renders a NormalizedError from the contract as an accessible alert with an
// optional retry action (only offered when the error is retryable). Free
// Command positional details are surfaced in human-readable form.

import type { ErrorCode, NormalizedError } from '../../shared/errors';
import type { FreeCommandErrorDetails } from '../../shared/free-command';

const FREE_COMMAND_CODES: ReadonlySet<ErrorCode> = new Set([
  'INVALID_FREE_COMMAND',
  'FORBIDDEN_EXECUTABLE',
  'FORBIDDEN_OPTION',
]);

function humanizeReason(reason: string): string {
  return reason.toLowerCase().replace(/_/g, ' ');
}

function readFreeDetails(error: NormalizedError): FreeCommandErrorDetails | null {
  if (!FREE_COMMAND_CODES.has(error.code)) return null;
  const details = error.details;
  if (typeof details !== 'object' || details === null || Array.isArray(details)) return null;
  if (!('reason' in details)) return null;
  // Narrowing boundary: SafeValue objects are cast to the exact details shape
  // declared by the contract for Free Command errors.
  return details as unknown as FreeCommandErrorDetails;
}

interface ErrorBannerProps {
  error: NormalizedError;
  onRetry?: () => void;
}

export function ErrorBanner({ error, onRetry }: ErrorBannerProps): JSX.Element {
  const freeDetails = readFreeDetails(error);

  if (error.code === 'CANCELLED') {
    return (
      <div className="banner banner-info" role="status">
        <span className="banner-code">{error.code}</span>
        <p>{error.message || 'Command cancelled.'}</p>
      </div>
    );
  }

  return (
    <div className="banner banner-error" role="alert">
      <span className="banner-code">{error.code}</span>
      <p>{error.message}</p>
      {freeDetails && (
        <p className="banner-details">
          {humanizeReason(String(freeDetails.reason))} at position {freeDetails.position} (column{' '}
          {freeDetails.column})
          {freeDetails.token ? ` near token "${freeDetails.token}"` : ''}
          {freeDetails.option ? ` for option ${freeDetails.option}` : ''}
          {freeDetails.executable ? ` in stage "${freeDetails.executable}"` : ''}
        </p>
      )}
      <p className="banner-meta">
        Stage: {error.stage} · Correlation ID: {error.correlationId}
      </p>
      {error.retryable && onRetry && (
        <button type="button" className="btn btn-secondary" onClick={onRetry}>
          Retry
        </button>
      )}
    </div>
  );
}
