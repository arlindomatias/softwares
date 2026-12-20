// src/renderer/components/DatabaseField.tsx
// Labelled, editable combobox for an NCBI database name (WAI-ARIA combobox
// pattern with a list popup). Opening it always shows every database; the
// list is filtered only after the user types. Any text is still accepted:
// the hints are suggestions, never an allowlist (docs/contracts.md section 11).

import { useEffect, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';
import { DATABASE_HINTS, type DatabaseHint } from '../lib/databases';

export interface DatabaseFieldProps {
  /** DOM id of the input (also used to derive the popup and error ids). */
  id: string;
  label: string;
  value: string;
  onChange: (value: string) => void;
  onBlur?: () => void;
  /** Validation message; when set the field is marked invalid and the message shown. */
  error?: string | null;
  options?: readonly DatabaseHint[];
}

function matches(option: DatabaseHint, text: string): boolean {
  const needle = text.trim().toLowerCase();
  if (needle === '') return true;
  return option.name.toLowerCase().includes(needle) || option.label.toLowerCase().includes(needle);
}

export function DatabaseField({
  id,
  label,
  value,
  onChange,
  onBlur,
  error = null,
  options = DATABASE_HINTS,
}: DatabaseFieldProps): JSX.Element {
  const listId = `${id}-listbox`;
  const errorId = `${id}-error`;
  const optionId = (name: string): string => `${id}-option-${name}`;

  const [open, setOpen] = useState(false);
  // null: show every database; a string: the user typed after opening.
  const [filter, setFilter] = useState<string | null>(null);
  const [activeIndex, setActiveIndex] = useState(-1);
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const visible = useMemo(
    () => (filter === null ? options : options.filter((option) => matches(option, filter))),
    [options, filter],
  );

  const openAll = (): void => {
    const current = options.findIndex((option) => option.name === value.trim().toLowerCase());
    setFilter(null);
    setActiveIndex(current);
    setOpen(true);
  };

  const close = (): void => {
    setOpen(false);
    setFilter(null);
    setActiveIndex(-1);
  };

  const choose = (option: DatabaseHint): void => {
    onChange(option.name);
    close();
    inputRef.current?.focus();
  };

  // Close on a click outside the field.
  useEffect(() => {
    if (!open) return undefined;
    const onDown = (event: MouseEvent): void => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) close();
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  // Keep the active option visible (jsdom has no scrollIntoView).
  useEffect(() => {
    if (!open || activeIndex < 0) return;
    const element = listRef.current?.children[activeIndex] as HTMLElement | undefined;
    if (element && typeof element.scrollIntoView === 'function') {
      element.scrollIntoView({ block: 'nearest' });
    }
  }, [open, activeIndex, visible]);

  const move = (delta: number): void => {
    if (visible.length === 0) return;
    setActiveIndex((index) => (index < 0 ? (delta > 0 ? 0 : visible.length - 1) : (index + delta + visible.length) % visible.length));
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>): void => {
    switch (event.key) {
      case 'ArrowDown':
        event.preventDefault();
        if (!open) openAll();
        else move(1);
        break;
      case 'ArrowUp':
        if (open) {
          event.preventDefault();
          move(-1);
        }
        break;
      case 'Enter':
        if (open && activeIndex >= 0 && visible[activeIndex]) {
          event.preventDefault();
          choose(visible[activeIndex]);
        } else if (open) {
          close();
        }
        break;
      case 'Escape':
        if (open) {
          event.preventDefault();
          event.stopPropagation();
          close();
        }
        break;
      case 'Tab':
        close();
        break;
      default:
        break;
    }
  };

  const typed = filter ?? value;
  const noMatch = open && visible.length === 0;
  const active = open && activeIndex >= 0 && visible[activeIndex] ? visible[activeIndex] : null;
  const current = value.trim().toLowerCase();

  return (
    <div className="field">
      <label className="field-label" htmlFor={id}>
        {label}
      </label>
      <div className="db-combo" ref={rootRef}>
        <input
          id={id}
          ref={inputRef}
          className="field-input"
          type="text"
          role="combobox"
          autoComplete="off"
          spellCheck={false}
          aria-expanded={open}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={active ? optionId(active.name) : undefined}
          aria-invalid={Boolean(error)}
          aria-describedby={error ? errorId : undefined}
          value={value}
          onChange={(event) => {
            onChange(event.target.value);
            setFilter(event.target.value);
            // No option is active while typing, so Enter submits the typed name unchanged.
            setActiveIndex(-1);
            setOpen(true);
          }}
          onClick={() => {
            if (!open) openAll();
          }}
          onKeyDown={onKeyDown}
          onBlur={() => {
            close();
            onBlur?.();
          }}
        />
        <button
          type="button"
          className="db-combo-toggle"
          tabIndex={-1}
          aria-label="Show all databases"
          aria-expanded={open}
          aria-controls={listId}
          onMouseDown={(event) => event.preventDefault()}
          onClick={() => {
            if (open) close();
            else openAll();
            inputRef.current?.focus();
          }}
        >
          <span aria-hidden="true">{'\u25BE'}</span>
        </button>
        <div className="db-combo-popup" hidden={!open}>
          <ul
            id={listId}
            ref={listRef}
            role="listbox"
            className="db-combo-list"
            aria-label="Database suggestions"
            hidden={!open || noMatch}
            onMouseDown={(event) => event.preventDefault()}
          >
            {open &&
              visible.map((option, index) => (
                <li
                  key={option.name}
                  id={optionId(option.name)}
                  role="option"
                  aria-selected={option.name === current}
                  className={`db-combo-option${index === activeIndex ? ' is-active' : ''}${option.name === current ? ' is-current' : ''}`}
                  onClick={() => choose(option)}
                >
                  <span className="db-combo-name">{option.name}</span> <span className="db-combo-label">{option.label}</span>
                </li>
              ))}
          </ul>
          {noMatch && (
            <p className="db-combo-empty" role="status">
              No suggestion matches &ldquo;{typed.trim()}&rdquo;. The name you typed will be used as is.
            </p>
          )}
        </div>
      </div>
      {error && (
        <span id={errorId} className="field-error" role="alert">
          {error}
        </span>
      )}
    </div>
  );
}
