// src/renderer/components/DataTableView.tsx
// Paginated, selectable table for structured results. Cell values are SafeValue
// from the contract and are always rendered as escaped React text.

import { useEffect, useMemo, useState } from 'react';
import type { SafeValue } from '../../shared/errors';
import { safeValueToString } from '../lib/validation';

export interface TableSelection {
  selected: ReadonlySet<string>;
  onToggle: (key: string) => void;
  onSelectPage: (keys: string[], selected: boolean) => void;
}

export interface TableColumn {
  /** Row field key the column reads from. */
  key: string;
  /** Visible header text (may differ from the field key). */
  header: string;
  /** Keep short values (IDs, years) on one line. */
  noWrap?: boolean;
  /** Display-only text for a cell; defaults to the generic SafeValue rendering. */
  render?: (value: SafeValue) => string;
}

interface DataTableViewProps {
  caption: string;
  columns: TableColumn[];
  rows: Array<Record<string, SafeValue>>;
  rowKey: (row: Record<string, SafeValue>, index: number) => string;
  selection?: TableSelection;
  pageSize?: number;
  /** Hide the Previous/Next row when every row fits one page (the caller pages). */
  hideSinglePagePagination?: boolean;
}

export function DataTableView({
  caption,
  columns,
  rows,
  rowKey,
  selection,
  pageSize = 50,
  hideSinglePagePagination = false,
}: DataTableViewProps): JSX.Element {
  const [page, setPage] = useState(0);
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));

  useEffect(() => {
    setPage(0);
  }, [rows.length]);

  const safePage = Math.min(page, pageCount - 1);
  const start = safePage * pageSize;
  const pageRows = useMemo(() => rows.slice(start, start + pageSize), [rows, start, pageSize]);
  const pageKeys = pageRows.map((row, offset) => rowKey(row, start + offset));
  const allPageSelected =
    selection !== undefined && pageKeys.length > 0 && pageKeys.every((key) => selection.selected.has(key));

  return (
    <div className="table-block">
      <div className="table-wrap">
        <table className="data-table">
          <caption className="table-caption">{caption}</caption>
          <thead>
            <tr>
              {selection && (
                <th scope="col" className="select-col">
                  <input
                    type="checkbox"
                    aria-label={`Select page rows of ${caption}`}
                    checked={allPageSelected}
                    disabled={pageKeys.length === 0}
                    onChange={(event) => selection.onSelectPage(pageKeys, event.target.checked)}
                  />
                </th>
              )}
              {columns.map((column) => (
                <th key={column.key} scope="col" className={column.noWrap ? 'nowrap-col' : undefined}>
                  {column.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {pageRows.map((row, offset) => {
              const key = rowKey(row, start + offset);
              const checked = selection ? selection.selected.has(key) : false;
              return (
                <tr key={key}>
                  {selection && (
                    <td className="select-col">
                      <input
                        type="checkbox"
                        aria-label={`Select row ${key}`}
                        checked={checked}
                        onChange={() => selection.onToggle(key)}
                      />
                    </td>
                  )}
                  {columns.map((column) => (
                    <td key={column.key} className={column.noWrap ? 'nowrap-col' : undefined}>{(column.render ?? safeValueToString)(row[column.key] ?? null)}</td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!(hideSinglePagePagination && pageCount === 1) && (
        <div className="pagination">
          <span className="muted">
            Rows {rows.length === 0 ? 0 : start + 1}–{Math.min(start + pageSize, rows.length)} of {rows.length}
          </span>
          <div className="pagination-buttons">
            <button
              type="button"
              className="btn btn-secondary btn-small"
              disabled={safePage === 0}
              onClick={() => setPage(safePage - 1)}
            >
              Previous
            </button>
            <button
              type="button"
              className="btn btn-secondary btn-small"
              disabled={safePage >= pageCount - 1}
              onClick={() => setPage(safePage + 1)}
            >
              Next
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
