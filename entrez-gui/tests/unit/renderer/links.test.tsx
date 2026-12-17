// @vitest-environment jsdom
// Links view: dbfrom/dbto validation for target mode, grouped link tables,
// selection follow-ups, and available link targets.

import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import type { IpcResult } from '../../../src/shared/errors';
import { LinksView } from '../../../src/renderer/views/LinksView';
import { useUiStore } from '../../../src/renderer/stores/uiStore';
import { resetRendererState, submitFrom } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { linksResult, normalizedError } from './helpers/fixtures';

let api: MockApi;

beforeEach(() => {
  api = resetRendererState();
});

afterEach(() => {
  cleanup();
});

function ok<T>(data: T): IpcResult<T> {
  return { ok: true, data };
}

function fillIds(ids: string): void {
  fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), { target: { value: ids } });
}

describe('LinksView', () => {
  it('shows an empty state before any links query runs', () => {
    render(<LinksView />);
    expect(screen.getByText('Run a links query to see linked IDs here.')).toBeInTheDocument();
  });

  it('requires IDs and, in target mode, a target database', () => {
    render(<LinksView />);
    const submit = screen.getByRole('button', { name: 'Run links' });
    expect(submit).toBeDisabled();

    fillIds('111');
    expect(submit).toBeEnabled();

    fireEvent.change(screen.getByLabelText(/^Relationship/), { target: { value: 'target' } });
    expect(submit).toBeDisabled();

    fireEvent.change(screen.getByLabelText(/Target database/), { target: { value: 'gene' } });
    expect(submit).toBeEnabled();
    expect(api.links.run).not.toHaveBeenCalled();
  });

  it('runs a neighbors query and renders grouped links', async () => {
    api.links.run.mockResolvedValue(ok(linksResult()));
    render(<LinksView />);
    fillIds('111');
    submitFrom(screen.getByRole('button', { name: 'Run links' }));

    expect(await screen.findByText(/pubmed → gene/)).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '100, 101' })).toBeInTheDocument();
    expect(screen.getByText('gene')).toBeInTheDocument();

    const payload = api.links.run.mock.calls[0][0].payload;
    expect(payload).toEqual({ db: 'pubmed', mode: 'neighbors', ids: ['111'] });
  });

  it('requires a target database in target mode before running', async () => {
    render(<LinksView />);
    fillIds('111');
    fireEvent.change(screen.getByLabelText(/^Relationship/), { target: { value: 'target' } });
    const target = screen.getByLabelText(/Target database/);
    fireEvent.change(target, { target: { value: 'not a db!' } });
    fireEvent.blur(target);

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Use a lowercase database name such as pubmed, protein, or nuccore.',
    );
    expect(screen.getByRole('button', { name: 'Run links' })).toBeDisabled();
    expect(api.links.run).not.toHaveBeenCalled();
  });

  it('hands selected link targets to the summary view', async () => {
    api.links.run.mockResolvedValue(ok(linksResult()));
    render(<LinksView />);
    fillIds('111');
    submitFrom(screen.getByRole('button', { name: 'Run links' }));
    expect(await screen.findByText(/pubmed → gene/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Select row 0:0' }));
    fireEvent.click(screen.getByRole('button', { name: /Summarize selected targets/ }));

    const state = useUiStore.getState();
    expect(state.activeView).toBe('summary');
    expect(state.draft?.ids).toEqual(['100', '101']);
    expect(state.draft?.db).toBe('pubmed');
  });

  it('shows a backend error banner', async () => {
    api.links.run.mockResolvedValue({
      ok: false,
      error: normalizedError('UPSTREAM_ERROR', { retryable: false, stage: 'pipeline' }),
    });
    render(<LinksView />);
    fillIds('111');
    submitFrom(screen.getByRole('button', { name: 'Run links' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('UPSTREAM_ERROR');
    expect(screen.getByRole('textbox', { name: /^IDs/ })).toHaveValue('111');
  });

  it('runs an available-targets query without IDs or history', async () => {
    api.links.run.mockResolvedValue(
      ok(linksResult({ mode: 'available', groups: [], availableTargets: ['pmc', 'protein'] })),
    );
    render(<LinksView />);

    // Selecting available mode: the default db (pubmed) is valid on its own,
    // so Run links starts enabled with no IDs and no history session, and
    // those fields are hidden.
    fireEvent.change(screen.getByLabelText(/^Relationship/), { target: { value: 'available' } });
    const submit = screen.getByRole('button', { name: 'Run links' });
    expect(submit).toBeEnabled();
    expect(screen.queryByLabelText(/^IDs/)).not.toBeInTheDocument();

    submitFrom(submit);

    expect(await screen.findByText(/available targets · mode available/)).toBeInTheDocument();
    expect(screen.getByText('pmc')).toBeInTheDocument();
    expect(screen.getByText('protein')).toBeInTheDocument();
    expect(screen.queryByText('No linked IDs were returned.')).not.toBeInTheDocument();

    // Payload carries only db and mode: no ids/webEnv/queryKey keys.
    const payload = api.links.run.mock.calls[0][0].payload;
    expect(payload).toEqual({ db: 'pubmed', mode: 'available' });
    expect(Object.keys(payload).sort()).toEqual(['db', 'mode']);
  });

  it('shows an empty state when available mode returns no targets', async () => {
    api.links.run.mockResolvedValue(
      ok(linksResult({ mode: 'available', groups: [], availableTargets: [] })),
    );
    render(<LinksView />);
    fireEvent.change(screen.getByLabelText(/^Relationship/), { target: { value: 'available' } });
    submitFrom(screen.getByRole('button', { name: 'Run links' }));

    expect(await screen.findByText('No available link targets were returned.')).toBeInTheDocument();
    expect(screen.queryByText('No linked IDs were returned.')).not.toBeInTheDocument();
  });

  it('reports an empty link result', async () => {
    api.links.run.mockResolvedValue(ok(linksResult({ groups: [], availableTargets: [] })));
    render(<LinksView />);
    fillIds('111');
    submitFrom(screen.getByRole('button', { name: 'Run links' }));

    expect(await screen.findByText('No linked IDs were returned.')).toBeInTheDocument();
  });
});
