// src/renderer/components/ParserOutputPanel.tsx
// Output viewer with a Tree/Table/Raw toggle. The contract returns a single
// ParserView per result, so the toggle offers exactly the views present:
// the structured view when the parser produced one, and the raw captured
// stdout (always available). Records from the result act as a table
// fallback when the parser view is not a table.

import { useEffect, useMemo, useState } from 'react';
import type { ParserOutput } from '../../shared/parser';
import type { RawOutput, SafeValue } from '../../shared/errors';
import { LIMITS } from '../../shared/limits';
import { truncate } from '../lib/format';
import { authorsCellText } from '../lib/authors';
import { XmlTreeView } from './XmlTreeView';
import { DataTableView } from './DataTableView';
import { CopyButton } from './CopyButton';
import { EmptyState } from './EmptyState';

type OutputViewKind = 'tree' | 'table' | 'raw';

const VIEW_LABELS: Record<OutputViewKind, string> = {
  tree: 'Tree',
  table: 'Table',
  raw: 'Raw',
};

interface FallbackTable {
  columns: string[];
  rows: Array<Record<string, SafeValue>>;
}

interface ParserOutputPanelProps {
  parser: ParserOutput;
  raw: RawOutput;
  fallbackTable?: FallbackTable | null;
}

export function ParserOutputPanel({ parser, raw, fallbackTable }: ParserOutputPanelProps): JSX.Element {
  const available = useMemo<OutputViewKind[]>(() => {
    const kinds: OutputViewKind[] = [];
    if (parser.view.kind === 'tree') kinds.push('tree');
    const hasTable = parser.view.kind === 'table' || (fallbackTable !== undefined && fallbackTable !== null && fallbackTable.rows.length > 0);
    if (hasTable) kinds.push('table');
    kinds.push('raw');
    return kinds;
  }, [parser, fallbackTable]);

  const [view, setView] = useState<OutputViewKind>(available[0]);

  useEffect(() => {
    if (!available.includes(view)) setView(available[0]);
  }, [available, view]);

  const tableData = useMemo(() => {
    if (parser.view.kind === 'table') {
      return { columns: parser.view.table.columns, rows: parser.view.table.rows, truncated: parser.view.table.truncated };
    }
    if (fallbackTable && fallbackTable.rows.length > 0) {
      return { columns: fallbackTable.columns, rows: fallbackTable.rows, truncated: false };
    }
    return null;
  }, [parser, fallbackTable]);

  return (
    <section className="output-panel" aria-label="Command output">
      <div className="toggle-group" role="group" aria-label="Output view">
        {available.map((kind) => (
          <button
            key={kind}
            type="button"
            className={`toggle-btn${view === kind ? ' toggle-btn-active' : ''}`}
            aria-pressed={view === kind}
            onClick={() => setView(kind)}
          >
            {VIEW_LABELS[kind]}
          </button>
        ))}
      </div>

      {view === 'tree' && parser.view.kind === 'tree' && <XmlTreeView root={parser.view.root} />}

      {view === 'table' && tableData && (
        <DataTableView
          caption={`Parsed records (${parser.schema})`}
          columns={tableData.columns.map((key) => (key === 'Authors' ? { key, header: key, render: authorsCellText } : { key, header: key }))}
          rows={tableData.rows}
          rowKey={(_row, index) => String(index)}
        />
      )}

      {view === 'table' && tableData === null && (
        <EmptyState message="No tabular view is available for this result." />
      )}

      {view === 'raw' && (
        <div className="raw-view">
          <div className="raw-toolbar">
            <span className="muted">Captured stdout ({parser.schema})</span>
            <CopyButton text={raw.stdout} label="Copy stdout" />
          </div>
          <pre className="output-pre" data-testid="raw-output">
            {truncate(raw.stdout, LIMITS.MAX_PREVIEW_TEXT_CHARS)}
          </pre>
        </div>
      )}
    </section>
  );
}
