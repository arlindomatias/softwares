// src/renderer/components/CommandMeta.tsx
// Execution metadata block: timing, byte counts, truncation flags, and
// per-stage exit outcomes for every CommandResultBase.

import type { CommandExecutionMeta, RawOutput } from '../../shared/errors';
import { formatBytes, formatDuration, formatTimestamp } from '../lib/format';

interface CommandMetaProps {
  execution: CommandExecutionMeta;
  raw?: RawOutput;
}

function stageOutcomeText(outcome: {
  index: number;
  exitCode: number | null;
  signal: string | null;
  killedBy: string;
}): string {
  const stage = `Stage ${outcome.index + 1}`;
  if (outcome.killedBy !== 'none') return `${stage}: killed by ${outcome.killedBy}`;
  if (outcome.signal) return `${stage}: signal ${outcome.signal}`;
  if (outcome.exitCode !== null) return `${stage}: exit ${outcome.exitCode}`;
  return `${stage}: no outcome`;
}

export function CommandMeta({ execution, raw }: CommandMetaProps): JSX.Element {
  return (
    <dl className="meta-grid">
      <div className="meta-item">
        <dt>Duration</dt>
        <dd>{formatDuration(execution.durationMs)}</dd>
      </div>
      <div className="meta-item">
        <dt>Started</dt>
        <dd>{formatTimestamp(execution.startedAt)}</dd>
      </div>
      <div className="meta-item">
        <dt>Finished</dt>
        <dd>{formatTimestamp(execution.finishedAt)}</dd>
      </div>
      <div className="meta-item">
        <dt>stdout</dt>
        <dd>
          {formatBytes(execution.stdoutBytes)}
          {raw?.stdoutTruncated ? ' (truncated)' : ''}
        </dd>
      </div>
      <div className="meta-item">
        <dt>stderr</dt>
        <dd>
          {formatBytes(execution.stderrBytes)}
          {raw?.stderrTruncated ? ' (truncated)' : ''}
        </dd>
      </div>
      <div className="meta-item">
        <dt>Stages</dt>
        <dd>
          <ul className="stage-outcomes">
            {execution.stageOutcomes.map((outcome) => (
              <li key={outcome.index}>{stageOutcomeText(outcome)}</li>
            ))}
          </ul>
        </dd>
      </div>
    </dl>
  );
}
