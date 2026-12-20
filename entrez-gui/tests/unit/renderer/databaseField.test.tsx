// @vitest-environment jsdom
// DatabaseField: editable combobox for NCBI database names, and its use in
// the Search, Summary, Fetch, and Links views.

import '@testing-library/jest-dom/vitest';
import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import type { IpcResult } from '../../../src/shared/errors';
import { DatabaseField } from '../../../src/renderer/components/DatabaseField';
import { DATABASE_HINTS } from '../../../src/renderer/lib/databases';
import { SearchView } from '../../../src/renderer/views/SearchView';
import { SummaryView } from '../../../src/renderer/views/SummaryView';
import { FetchView } from '../../../src/renderer/views/FetchView';
import { LinksView } from '../../../src/renderer/views/LinksView';
import { resetRendererState, submitFrom } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { fetchResult, linksResult, searchResult, summaryResult } from './helpers/fixtures';

let api: MockApi;

beforeEach(() => {
  api = resetRendererState();
  // jsdom has no scrollIntoView; the component must tolerate that and use it when present.
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  cleanup();
  delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
});

function ok<T>(data: T): IpcResult<T> {
  return { ok: true, data };
}

interface HarnessProps {
  initial?: string;
  error?: string | null;
  onSubmit?: () => void;
  onBlur?: () => void;
}

function Harness({ initial = 'pubmed', error = null, onSubmit, onBlur }: HarnessProps): JSX.Element {
  const [value, setValue] = useState(initial);
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit?.();
      }}
    >
      <DatabaseField id="test-db" label="Database" value={value} onChange={setValue} onBlur={onBlur} error={error} />
    </form>
  );
}

const field = () => screen.getByRole('combobox', { name: 'Database' });
const options = () => within(screen.getByRole('listbox', { hidden: false })).getAllByRole('option');

describe('DatabaseField', () => {
  it('is closed on keyboard focus and has the combobox attributes', () => {
    render(<Harness />);
    field().focus();
    expect(field()).toHaveAttribute('aria-expanded', 'false');
    expect(field()).toHaveAttribute('aria-autocomplete', 'list');
    expect(field()).toHaveAttribute('aria-controls', 'test-db-listbox');
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('opens with every database on click although the value is pubmed, with the current one selected', () => {
    render(<Harness initial="pubmed" />);
    fireEvent.click(field());
    expect(field()).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('listbox')).toHaveAttribute('id', 'test-db-listbox');
    expect(options()).toHaveLength(DATABASE_HINTS.length);
    expect(DATABASE_HINTS.length).toBeGreaterThan(30);
    expect(screen.getByRole('option', { name: /^gds GEO DataSets$/ })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: /^pubmed PubMed$/ })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: /^gene Gene$/ })).toHaveAttribute('aria-selected', 'false');
    expect(field()).toHaveAttribute('aria-activedescendant', 'test-db-option-pubmed');
  });

  it('scrolls the current option into view when it opens', () => {
    render(<Harness initial="sra" />);
    fireEvent.click(field());
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
    expect(field()).toHaveAttribute('aria-activedescendant', 'test-db-option-sra');
  });

  it('works when scrollIntoView does not exist', () => {
    delete (Element.prototype as { scrollIntoView?: unknown }).scrollIntoView;
    render(<Harness />);
    expect(() => fireEvent.click(field())).not.toThrow();
  });

  it('opens with the arrow button and closes with it', () => {
    render(<Harness />);
    const button = screen.getByRole('button', { name: 'Show all databases' });
    fireEvent.click(button);
    expect(options()).toHaveLength(DATABASE_HINTS.length);
    fireEvent.click(button);
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('opens with ArrowDown and Alt+ArrowDown', () => {
    render(<Harness initial="gene" />);
    fireEvent.keyDown(field(), { key: 'ArrowDown' });
    expect(options()).toHaveLength(DATABASE_HINTS.length);
    expect(field()).toHaveAttribute('aria-activedescendant', 'test-db-option-gene');
    fireEvent.keyDown(field(), { key: 'Escape' });
    fireEvent.keyDown(field(), { key: 'ArrowDown', altKey: true });
    expect(options()).toHaveLength(DATABASE_HINTS.length);
  });

  it('filters by name or label, case-insensitively, only after typing', () => {
    render(<Harness />);
    fireEvent.click(field());
    fireEvent.change(field(), { target: { value: 'GEO' } });
    const names = options().map((option) => option.textContent);
    expect(names).toEqual(expect.arrayContaining(['gds GEO DataSets', 'geoprofiles GEO Profiles']));
    expect(names.length).toBeLessThan(DATABASE_HINTS.length);
    expect(names.every((text) => /geo/i.test(text ?? ''))).toBe(true);
    fireEvent.change(field(), { target: { value: 'sequence read' } });
    expect(options().map((option) => option.textContent)).toEqual(['sra Sequence Read Archive']);
  });

  it('chooses the active option with the arrow keys and Enter without submitting', () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    fireEvent.click(field());
    fireEvent.keyDown(field(), { key: 'ArrowDown' });
    fireEvent.keyDown(field(), { key: 'ArrowDown' });
    expect(field()).toHaveAttribute('aria-activedescendant', 'test-db-option-gene');
    // fireEvent returns false when the default action (implicit submit) was cancelled.
    expect(fireEvent.keyDown(field(), { key: 'Enter' })).toBe(false);
    expect(field()).toHaveValue('gene');
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(onSubmit).not.toHaveBeenCalled();
    // A second Enter, with the list closed, is left to the form.
    expect(fireEvent.keyDown(field(), { key: 'Enter' })).toBe(true);
  });

  it('moves up with ArrowUp and wraps around', () => {
    render(<Harness />);
    fireEvent.click(field());
    fireEvent.keyDown(field(), { key: 'ArrowUp' });
    expect(field()).toHaveAttribute(
      'aria-activedescendant',
      `test-db-option-${DATABASE_HINTS[DATABASE_HINTS.length - 1].name}`,
    );
  });

  it('chooses an option with the mouse', () => {
    render(<Harness />);
    fireEvent.click(field());
    fireEvent.click(screen.getByRole('option', { name: /^clinvar / }));
    expect(field()).toHaveValue('clinvar');
    expect(screen.queryByRole('listbox')).toBeNull();
  });

  it('closes with Escape and keeps the value', () => {
    render(<Harness initial="pubmed" />);
    fireEvent.click(field());
    fireEvent.keyDown(field(), { key: 'ArrowDown' });
    fireEvent.keyDown(field(), { key: 'Escape' });
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(field()).toHaveValue('pubmed');
    expect(field()).toHaveAttribute('aria-expanded', 'false');
  });

  it('closes on Tab and on an outside click, keeping the value', () => {
    render(
      <div>
        <Harness initial="pubmed" />
        <button type="button">elsewhere</button>
      </div>,
    );
    fireEvent.click(field());
    fireEvent.keyDown(field(), { key: 'Tab' });
    expect(screen.queryByRole('listbox')).toBeNull();
    fireEvent.click(field());
    expect(screen.getByRole('listbox')).toBeInTheDocument();
    fireEvent.mouseDown(screen.getByRole('button', { name: 'elsewhere' }));
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(field()).toHaveValue('pubmed');
  });

  it('keeps free text and submits it with Enter when no option is active', () => {
    const onSubmit = vi.fn();
    render(<Harness onSubmit={onSubmit} />);
    fireEvent.change(field(), { target: { value: 'newdb' } });
    expect(field()).toHaveValue('newdb');
    expect(screen.getByRole('status')).toHaveTextContent('The name you typed will be used as is.');
    expect(screen.getByRole('status')).toHaveTextContent('newdb');
    expect(screen.queryByRole('listbox')).toBeNull();
    expect(field()).not.toHaveAttribute('aria-activedescendant');
    fireEvent.keyDown(field(), { key: 'Enter' });
    expect(field()).toHaveValue('newdb');
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('keeps blur validation, aria-invalid, and the link to the error', () => {
    const onBlur = vi.fn();
    render(<Harness error="Database is required." onBlur={onBlur} />);
    expect(field()).toHaveAttribute('aria-invalid', 'true');
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Database is required.');
    expect(field()).toHaveAttribute('aria-describedby', alert.id);
    expect(field()).toHaveAccessibleName('Database');
    fireEvent.blur(field());
    expect(onBlur).toHaveBeenCalledTimes(1);
  });

  it('does not put the option texts in the accessible name', () => {
    render(<Harness />);
    fireEvent.click(field());
    expect(screen.getByLabelText('Database', { selector: 'input' })).toBe(field());
    expect(field()).toHaveAccessibleName('Database');
  });

  it('starts an empty field (links target case) with every database', () => {
    render(<Harness initial="" />);
    fireEvent.click(field());
    expect(options()).toHaveLength(DATABASE_HINTS.length);
    expect(options().every((option) => option.getAttribute('aria-selected') === 'false')).toBe(true);
    // Nothing is preselected, so Enter cannot fill in a database by accident.
    expect(field()).not.toHaveAttribute('aria-activedescendant');
    fireEvent.keyDown(field(), { key: 'ArrowDown' });
    expect(field()).toHaveAttribute('aria-activedescendant', 'test-db-option-pubmed');
  });

  it('never replaces a typed name with a partial match on Enter', () => {
    render(<Harness />);
    fireEvent.change(field(), { target: { value: 'geo' } });
    expect(options().map((option) => option.id)).toContain('test-db-option-gds');
    expect(field()).not.toHaveAttribute('aria-activedescendant');
    // Not prevented: the form submits, with the name as typed.
    expect(fireEvent.keyDown(field(), { key: 'Enter' })).toBe(true);
    expect(field()).toHaveValue('geo');
    expect(field()).toHaveAttribute('aria-expanded', 'false');
  });
});

describe('database hints', () => {
  it('has unique names, the common ones first, and none of the removed databases', () => {
    const names = DATABASE_HINTS.map((hint) => hint.name);
    expect(new Set(names).size).toBe(names.length);
    expect(names.slice(0, 3)).toEqual(['pubmed', 'pmc', 'gene']);
    const rest = names.slice(14);
    expect([...rest].sort()).toEqual(rest);
    for (const removed of ['geo', 'homologene', 'popset', 'probe', 'unigene', 'uniprot']) {
      expect(names).not.toContain(removed);
    }
  });
});

describe('DatabaseField in the views', () => {
  const pick = (name: string, id: string): void => {
    fireEvent.click(document.getElementById(id) as HTMLElement);
    fireEvent.click(screen.getByRole('option', { name: new RegExp(`^${name} `) }));
  };

  it('Search sends the chosen database', async () => {
    api.search.run.mockResolvedValue(ok(searchResult({ db: 'gene' })));
    render(<SearchView />);
    pick('gene', 'search-db');
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), { target: { value: 'brca1' } });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));
    await screen.findByText(/^Showing /);
    expect(api.search.run.mock.calls[0][0].payload.db).toBe('gene');
  });

  it('Search sends a free-text database that passes validation', async () => {
    api.search.run.mockResolvedValue(ok(searchResult({ db: 'newdb' })));
    render(<SearchView />);
    fireEvent.change(document.getElementById('search-db') as HTMLElement, { target: { value: 'newdb' } });
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), { target: { value: 'x' } });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));
    await screen.findByText(/^Showing /);
    expect(api.search.run.mock.calls[0][0].payload.db).toBe('newdb');
  });

  it('Summary sends the chosen database', async () => {
    api.summary.run.mockResolvedValue(ok(summaryResult()));
    render(<SummaryView />);
    pick('protein', 'summary-db');
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), { target: { value: '111' } });
    submitFrom(screen.getByRole('button', { name: 'Run summary' }));
    await vi.waitFor(() => expect(api.summary.run).toHaveBeenCalled());
    expect(api.summary.run.mock.calls[0][0].payload.db).toBe('protein');
  });

  it('Fetch sends the chosen database', async () => {
    api.fetch.run.mockResolvedValue(ok(fetchResult()));
    render(<FetchView />);
    pick('nuccore', 'fetch-db');
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), { target: { value: '111' } });
    submitFrom(screen.getByRole('button', { name: 'Run fetch' }));
    await vi.waitFor(() => expect(api.fetch.run).toHaveBeenCalled());
    expect(api.fetch.run.mock.calls[0][0].payload.db).toBe('nuccore');
  });

  it('Links sends the chosen source and target databases (target starts empty)', async () => {
    api.links.run.mockResolvedValue(ok(linksResult()));
    render(<LinksView />);
    fireEvent.change(screen.getByLabelText(/^Relationship/), { target: { value: 'target' } });
    expect(screen.getByRole('combobox', { name: 'Target database (dbto)' })).toHaveValue('');
    pick('gene', 'links-db');
    expect(screen.getByRole('combobox', { name: 'Source database (dbfrom)' })).toHaveValue('gene');
    pick('gds', 'links-target');
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), { target: { value: '111' } });
    submitFrom(screen.getByRole('button', { name: 'Run links' }));
    await vi.waitFor(() => expect(api.links.run).toHaveBeenCalled());
    const payload = api.links.run.mock.calls[0][0].payload;
    expect(payload.db).toBe('gene');
    expect(payload.targetDb).toBe('gds');
  });

  it('still shows the validation error for an invalid typed name on blur', () => {
    render(<SummaryView />);
    const input = document.getElementById('summary-db') as HTMLElement;
    fireEvent.change(input, { target: { value: 'not a db!' } });
    fireEvent.blur(input);
    expect(screen.getByRole('alert')).toHaveTextContent('Use a lowercase database name');
    expect(input).toHaveAttribute('aria-invalid', 'true');
  });
});
