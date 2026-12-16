// src/renderer/components/RawOutputDetails.tsx
// Collapsible raw stdout/stderr view for structured results. Display output
// is bounded by LIMITS.MAX_PREVIEW_TEXT_CHARS so multi-MiB captures never
// freeze the renderer; full output remains available through export.

import type { RawOutput } from '../../shared/errors';
import { LIMITS } from '../../shared/limits';
import { truncate } from '../lib/format';
import { CopyButton } from './CopyButton';

interface RawOutputDetailsProps {
  raw: RawOutput;
}

export function RawOutputDetails({ raw }: RawOutputDetailsProps): JSX.Element {
  const stdout = truncate(raw.stdout, LIMITS.MAX_PREVIEW_TEXT_CHARS);
  const stderr = truncate(raw.stderr, LIMITS.MAX_PREVIEW_TEXT_CHARS);

  return (
    <details className="raw-details">
      <summary>Raw output</summary>
      <div className="raw-toolbar">
        <span className="muted">
          stdout · {raw.stdoutTruncated ? 'truncated by output limit' : 'complete'}
          {raw.stdout.length > LIMITS.MAX_PREVIEW_TEXT_CHARS ? ' · preview only' : ''}
        </span>
        <CopyButton text={raw.stdout} label="Copy stdout" />
      </div>
      <pre className="output-pre" data-testid="raw-stdout">
        {stdout}
      </pre>
      {raw.stderr.length > 0 && (
        <>
          <div className="raw-toolbar">
            <span className="muted">
              stderr · {raw.stderrTruncated ? 'truncated by output limit' : 'complete'}
            </span>
            <CopyButton text={raw.stderr} label="Copy stderr" />
          </div>
          <pre className="output-pre output-pre-stderr">{stderr}</pre>
        </>
      )}
    </details>
  );
}
