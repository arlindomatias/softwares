// @vitest-environment jsdom
// Search view: validation, success rendering, backend errors with retry,
// cancellation, history save, selection follow-ups, and output escaping.

import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { IpcResult } from '../../../src/shared/errors';
import type { CommandProgress } from '../../../src/shared/app';
import type { SearchResult } from '../../../src/shared/domain';
import { SearchView } from '../../../src/renderer/views/SearchView';
import { useUiStore } from '../../../src/renderer/stores/uiStore';
import { resetRendererState, submitFrom } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { normalizedError, searchResult } from './helpers/fixtures';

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

describe('SearchView', () => {
  it('shows an empty state before any search runs', () => {
    render(<SearchView />);
    expect(screen.getByText('Run a search to see results here.')).toBeInTheDocument();
  });

  it('disables submission until the term is valid', () => {
    render(<SearchView />);
    const submit = screen.getByRole('button', { name: 'Run search' });
    expect(submit).toBeDisabled();

    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: 'asthma' },
    });
    expect(submit).toBeEnabled();
  });

  it('runs the search with a normalized payload and renders the result', async () => {
    api.search.run.mockResolvedValue(ok(searchResult()));
    render(<SearchView />);

    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: '  asthma\npatients  ' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));

    expect(await screen.findByText('1,234')).toBeInTheDocument();
    expect(screen.getByText('asthma[All Fields]')).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '111' })).toBeInTheDocument();

    const request = api.search.run.mock.calls[0][0];
    expect(request.apiVersion).toBe(1);
    expect(request.requestId).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
    // Newlines and surrounding whitespace collapse to single spaces.
    expect(request.payload).toEqual({
      db: 'pubmed',
      term: 'asthma patients',
      retmax: 20,
      retstart: 0,
    });
  });

  it('flags an invalid date filter and keeps submission disabled', () => {
    render(<SearchView />);
    const mindate = screen.getByLabelText(/From date/);
    fireEvent.change(mindate, { target: { value: 'banana' } });
    fireEvent.blur(mindate);

    expect(screen.getByRole('alert')).toHaveTextContent(
      'Start date must look like 2024, 2024/05, or 2024/05/17.',
    );
    expect(screen.getByRole('button', { name: 'Run search' })).toBeDisabled();
    expect(api.search.run).not.toHaveBeenCalled();
  });

  it('shows a backend error and retries with the same payload', async () => {
    api.search.run.mockResolvedValueOnce(ok(searchResult({ count: 0, ids: [] })));
    render(<SearchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: 'asthma' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));

    // First run succeeds but matches nothing: empty result state.
    expect(await screen.findByText('The search matched no IDs in this page.')).toBeInTheDocument();

    // Second run hits a retryable backend failure.
    api.search.run.mockResolvedValueOnce({
      ok: false,
      error: normalizedError('UPSTREAM_ERROR', { retryable: true, stage: 'pipeline' }),
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('UPSTREAM_ERROR');
    expect(alert).toHaveTextContent('Correlation ID: req_err0000001');

    // Retry replays the identical payload successfully.
    api.search.run.mockResolvedValueOnce(ok(searchResult()));
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));

    await waitFor(() => expect(api.search.run).toHaveBeenCalledTimes(3));
    expect(await screen.findByText('1,234')).toBeInTheDocument();
    expect(api.search.run.mock.calls[2][0].payload).toEqual(api.search.run.mock.calls[1][0].payload);
  });

  it('keeps the form values after a recoverable backend error', async () => {
    api.search.run.mockResolvedValue({
      ok: false,
      error: normalizedError('NETWORK_ERROR', { retryable: true }),
    });
    render(<SearchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: 'asthma' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('NETWORK_ERROR');
    expect(screen.getByRole('textbox', { name: /Search term/ })).toHaveValue('asthma');
  });

  it('cancels a running search through the bridge', async () => {
    let resolveRun: (value: IpcResult<SearchResult>) => void = () => undefined;
    api.search.run.mockReturnValue(
      new Promise<IpcResult<SearchResult>>((resolve) => {
        resolveRun = resolve;
      }),
    );
    render(<SearchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: 'asthma' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));

    expect(await screen.findByText('Running esearch…')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));

    await waitFor(() => expect(api.commands.cancel).toHaveBeenCalledTimes(1));
    const runRequest = api.search.run.mock.calls[0][0];
    const cancelRequest = api.commands.cancel.mock.calls[0][0];
    expect(cancelRequest.payload.targetRequestId).toBe(runRequest.requestId);

    resolveRun({ ok: false, error: normalizedError('CANCELLED', { stage: 'pipeline' }) });
    expect(await screen.findByText('CANCELLED')).toBeInTheDocument();
  });

  it('saves the query to local history and shows a notice', async () => {
    api.search.run.mockResolvedValue(ok(searchResult()));
    api.history.save.mockResolvedValue(
      ok({ requestId: 'req_histsave001', warnings: [], historyId: 'histlocal001', removed: true }),
    );
    render(<SearchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: 'asthma' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));
    expect(await screen.findByText('1,234')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Save query to history' }));

    await waitFor(() => expect(api.history.save).toHaveBeenCalledTimes(1));
    const payload = api.history.save.mock.calls[0][0].payload;
    expect(payload.entry.operation).toBe('search');
    expect(payload.entry.request.params).toMatchObject({ term: 'asthma', retmax: 20 });
    await waitFor(() =>
      expect(useUiStore.getState().notice).toBe('Search saved to local history.'),
    );
  });

  it('hands selected IDs to the summary view', async () => {
    api.search.run.mockResolvedValue(ok(searchResult()));
    render(<SearchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: 'asthma' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));
    expect(await screen.findByText('1,234')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Select row 111' }));
    fireEvent.click(screen.getByRole('button', { name: /Summarize selected/ }));

    const state = useUiStore.getState();
    expect(state.activeView).toBe('summary');
    expect(state.draft?.ids).toEqual(['111']);
    expect(state.draft?.db).toBe('pubmed');
  });

  it('renders script-like query translations as inert text', async () => {
    api.search.run.mockResolvedValue(
      ok(searchResult({ queryTranslation: '<script>window.__pwned = true</script>' })),
    );
    render(<SearchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: 'asthma' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));

    expect(await screen.findByText('1,234')).toBeInTheDocument();
    expect(document.querySelector('script')).toBeNull();
    expect((window as unknown as Record<string, unknown>).__pwned).toBeUndefined();
    expect(screen.getByText('<script>window.__pwned = true</script>')).toBeInTheDocument();
  });

  it('renders progress events while the search runs (UI-01)', async () => {
    let resolveRun: (value: IpcResult<SearchResult>) => void = () => undefined;
    api.search.run.mockReturnValue(
      new Promise<IpcResult<SearchResult>>((resolve) => {
        resolveRun = resolve;
      }),
    );
    render(<SearchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /Search term/ }), {
      target: { value: 'asthma' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run search' }));

    // Loading state appears while the pending run is in flight.
    expect(await screen.findByRole('status')).toHaveTextContent('Running esearch…');

    // Emit a progress event through the captured onProgress subscription.
    const progressCallback = api.events.onProgress.mock.calls[0][0] as (
      event: CommandProgress,
    ) => void;
    act(() => {
      progressCallback({
        requestId: api.search.run.mock.calls[0][0].requestId,
        phase: 'running',
        percent: 42,
        message: 'Fetching PubMed records…',
      });
    });

    const status = screen.getByRole('status');
    expect(status).toHaveTextContent('Fetching PubMed records…');
    expect(status).toHaveTextContent('42%');
    expect(document.querySelector('progress')).toHaveAttribute('value', '42');

    // Settle the run inside act so the final render flushes cleanly.
    await act(async () => {
      resolveRun({ ok: true, data: searchResult() });
    });
    expect(await screen.findByText('1,234')).toBeInTheDocument();
  });
});
