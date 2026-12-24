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

describe('SearchView paging, columns, and sorting', () => {
  const termBox = () => screen.getByRole('textbox', { name: /Search term/ });
  const runButton = () => screen.getByRole('button', { name: 'Run search' });
  const prev = () => screen.getByRole('button', { name: 'Previous' });
  const next = () => screen.getByRole('button', { name: 'Next' });

  async function runFirst(result: SearchResult, term = 'asthma'): Promise<void> {
    api.search.run.mockResolvedValueOnce(ok(result));
    render(<SearchView />);
    fireEvent.change(termBox(), { target: { value: term } });
    submitFrom(runButton());
    await screen.findByText(/^Showing /);
  }

  it('offers page sizes 10, 20, 50, 100 (default 20) instead of the retmax and retstart inputs', () => {
    render(<SearchView />);
    const select = screen.getByRole('combobox', { name: /Results per page/ });
    expect(select).toHaveValue('20');
    expect(Array.from((select as HTMLSelectElement).options).map((o) => o.value)).toEqual(['10', '20', '50', '100']);
    expect(screen.queryByLabelText(/retmax/i)).toBeNull();
    expect(screen.queryByLabelText(/retstart/i)).toBeNull();
    expect(screen.queryByLabelText(/Start offset/)).toBeNull();
  });

  it('offers Default, relevance, pub date, Author, and Journal as sort options', () => {
    render(<SearchView />);
    const sort = screen.getByRole('combobox', { name: /^Sort/ }) as HTMLSelectElement;
    expect(Array.from(sort.options).map((o) => o.textContent)).toEqual(['Default', 'relevance', 'pub date', 'Author', 'Journal']);
  });

  it('sends the selected page size and the sort with a new search', async () => {
    api.search.run.mockResolvedValue(ok(searchResult()));
    render(<SearchView />);
    fireEvent.change(termBox(), { target: { value: 'asthma' } });
    fireEvent.change(screen.getByRole('combobox', { name: /Results per page/ }), { target: { value: '50' } });
    fireEvent.change(screen.getByRole('combobox', { name: /^Sort/ }), { target: { value: 'Journal' } });
    submitFrom(runButton());
    await screen.findByText(/^Showing /);
    expect(api.search.run.mock.calls[0][0].payload).toEqual({ db: 'pubmed', term: 'asthma', retmax: 50, retstart: 0, sort: 'Journal' });
  });

  it('shows "Showing X-Y of N", disables Previous on the first page, and Next reruns the executed payload at the next offset', async () => {
    await runFirst(searchResult({ ids: ['1', '2', '3'], count: 45, retmax: 20 }));
    expect(screen.getByText('Showing 1-3 of 45')).toBeInTheDocument();
    expect(prev()).toBeDisabled();
    expect(next()).toBeEnabled();

    // Unsaved edits after the run must not leak into the page change.
    fireEvent.change(termBox(), { target: { value: 'something else' } });
    fireEvent.change(screen.getByRole('combobox', { name: /Results per page/ }), { target: { value: '100' } });
    api.search.run.mockResolvedValueOnce(ok(searchResult({ requestId: 'req_search_000002', ids: ['4', '5', '6'], count: 45, retstart: 20 })));
    fireEvent.click(next());

    await screen.findByText('Showing 21-23 of 45');
    expect(api.search.run).toHaveBeenCalledTimes(2);
    expect(api.search.run.mock.calls[1][0].payload).toEqual({ db: 'pubmed', term: 'asthma', retmax: 20, retstart: 20 });
    expect(prev()).toBeEnabled();

    api.search.run.mockResolvedValueOnce(ok(searchResult({ requestId: 'req_search_000003', ids: ['1'], count: 45, retstart: 0 })));
    fireEvent.click(prev());
    await waitFor(() => expect(api.search.run).toHaveBeenCalledTimes(3));
    expect(api.search.run.mock.calls[2][0].payload.retstart).toBe(0);
  });

  it('disables Next on the last page and Previous/Next while a page loads', async () => {
    await runFirst(searchResult({ ids: ['1', '2'], count: 22, retstart: 20 }));
    expect(next()).toBeDisabled();
    expect(prev()).toBeEnabled();

    let resolveRun: (value: IpcResult<SearchResult>) => void = () => undefined;
    api.search.run.mockReturnValueOnce(new Promise<IpcResult<SearchResult>>((resolve) => { resolveRun = resolve; }));
    fireEvent.click(prev());
    await screen.findByText('Running esearch…');
    expect(prev()).toBeDisabled();
    expect(next()).toBeDisabled();
    // The previous page stays on screen while the new one loads.
    expect(screen.getByText('Showing 21-22 of 22')).toBeInTheDocument();
    await act(async () => { resolveRun(ok(searchResult({ requestId: 'req_search_000004', ids: ['1'], count: 22, retstart: 0 }))); });
    await screen.findByText('Showing 1-1 of 22');
  });

  it('a new search resets to the first page', async () => {
    await runFirst(searchResult({ ids: ['1', '2'], count: 100, retstart: 40 }));
    api.search.run.mockResolvedValueOnce(ok(searchResult({ requestId: 'req_search_000005', ids: ['9'], count: 3 })));
    fireEvent.change(termBox(), { target: { value: 'another' } });
    submitFrom(runButton());
    await waitFor(() => expect(api.search.run).toHaveBeenCalledTimes(2));
    expect(api.search.run.mock.calls[1][0].payload).toMatchObject({ term: 'another', retstart: 0 });
  });

  it('stops Next at the PubMed limit and says that only the first 9,999 records are returned', async () => {
    await runFirst(searchResult({ ids: Array.from({ length: 20 }, (_, i) => String(i)), count: 248047, retstart: 9960 }));
    expect(next()).toBeEnabled();
    expect(screen.getByText(/PubMed returns only the first 9,999 records/)).toBeInTheDocument();
    cleanup();

    api.search.run.mockResolvedValueOnce(ok(searchResult({ ids: Array.from({ length: 19 }, (_, i) => String(i)), count: 248047, retstart: 9980 })));
    render(<SearchView />);
    fireEvent.change(termBox(), { target: { value: 'asthma' } });
    submitFrom(runButton());
    await screen.findByText('Showing 9,981-9,999 of 248,047');
    expect(next()).toBeDisabled();
  });

  it('does not apply the PubMed limit to other databases', async () => {
    api.search.run.mockResolvedValueOnce(ok(searchResult({ db: 'gene', ids: ['1'], count: 248047, retstart: 9980 })));
    render(<SearchView />);
    fireEvent.change(screen.getByRole('combobox', { name: /Database/ }), { target: { value: 'gene' } });
    fireEvent.change(termBox(), { target: { value: 'brca1' } });
    submitFrom(runButton());
    await screen.findByText(/^Showing /);
    expect(next()).toBeEnabled();
    expect(screen.queryByText(/first 9,999 records/)).toBeNull();
  });

  it('shows UID, Title, Authors, and Year when the records have them, with "et al." after three authors', async () => {
    await runFirst(searchResult({
      ids: ['111', '222'],
      records: [
        { uid: '111', title: 'Asthma and cancer', authors: ['A One', 'B Two', 'C Three', 'D Four'], year: '2014' },
        { uid: '222', title: 'Second', authors: ['E Five'], year: '2013' },
      ],
    }));
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['', 'UID', 'Title', 'Authors', 'Year']);
    expect(screen.getByRole('cell', { name: 'Asthma and cancer' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'A One, B Two, C Three, et al.' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'E Five' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: '2013' })).toBeInTheDocument();
  });

  it('shows only the columns that have data', async () => {
    await runFirst(searchResult({ ids: ['672'], count: 1, records: [{ uid: '672', title: 'BRCA1 DNA repair associated' }] }));
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['', 'UID', 'Title']);
    cleanup();

    api.search.run.mockResolvedValueOnce(ok(searchResult({ ids: ['111', '222'], count: 2, records: undefined, warnings: ['Titles, authors, and years are unavailable: x'] })));
    render(<SearchView />);
    fireEvent.change(termBox(), { target: { value: 'asthma' } });
    submitFrom(runButton());
    await screen.findByText('Showing 1-2 of 2');
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toEqual(['', 'UID']);
    expect(screen.getByText('Titles, authors, and years are unavailable: x')).toBeInTheDocument();
  });

  it('renders markup-like titles as text and keeps row selection and follow-ups working', async () => {
    await runFirst(searchResult({ ids: ['111', '222'], count: 2, records: [{ uid: '111', title: '<img src=x onerror="window.__t=1"> hi' }, { uid: '222', title: 'ok' }] }));
    expect(screen.getByRole('cell', { name: '<img src=x onerror="window.__t=1"> hi' })).toBeInTheDocument();
    expect(document.querySelector('table img')).toBeNull();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Select row 222' }));
    fireEvent.click(screen.getByRole('button', { name: /Fetch selected/ }));
    expect(useUiStore.getState().activeView).toBe('fetch');
    expect(useUiStore.getState().draft?.ids).toEqual(['222']);
  });

  it('keeps the first page session note and does not ask for a new session on page changes', async () => {
    api.search.run.mockResolvedValueOnce(ok(searchResult({ ids: ['1', '2'], count: 45, webEnv: 'MCID_1', queryKey: 3 })));
    render(<SearchView />);
    fireEvent.change(termBox(), { target: { value: 'asthma' } });
    fireEvent.click(screen.getByRole('checkbox', { name: /NCBI history server/ }));
    submitFrom(runButton());
    await screen.findByText('NCBI history session created (query key 3).');
    expect(api.search.run.mock.calls[0][0].payload.useHistory).toBe(true);

    api.search.run.mockResolvedValueOnce(ok(searchResult({ requestId: 'req_search_000006', ids: ['3', '4'], count: 45, retstart: 20 })));
    fireEvent.click(next());
    await screen.findByText('Showing 21-22 of 45');
    expect(api.search.run.mock.calls[1][0].payload).not.toHaveProperty('useHistory');
    expect(api.search.run.mock.calls[1][0].payload.retstart).toBe(20);
    expect(screen.getByText('NCBI history session created (query key 3).')).toBeInTheDocument();

    // A new search asks for a session again and drops the old note when it has none.
    api.search.run.mockResolvedValueOnce(ok(searchResult({ requestId: 'req_search_000007', ids: ['5'], count: 1 })));
    submitFrom(runButton());
    await waitFor(() => expect(api.search.run).toHaveBeenCalledTimes(3));
    expect(api.search.run.mock.calls[2][0].payload.useHistory).toBe(true);
    await waitFor(() => expect(screen.queryByText(/NCBI history session created/)).toBeNull());
  });

  it('keeps the page on screen with the error and retries the same page when a page change fails', async () => {
    await runFirst(searchResult({ ids: ['1', '2'], count: 45 }));
    api.search.run.mockResolvedValueOnce({ ok: false, error: normalizedError('NETWORK_ERROR', { retryable: true }) });
    fireEvent.click(next());
    expect(await screen.findByRole('alert')).toHaveTextContent('NETWORK_ERROR');
    expect(screen.getByText('Showing 1-2 of 45')).toBeInTheDocument();

    api.search.run.mockResolvedValueOnce(ok(searchResult({ requestId: 'req_search_000008', ids: ['3'], count: 45, retstart: 20 })));
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await screen.findByText('Showing 21-21 of 45');
    expect(api.search.run.mock.calls[2][0].payload).toEqual(api.search.run.mock.calls[1][0].payload);
    expect(api.search.run.mock.calls[2][0].payload).not.toHaveProperty('useHistory');
  });

  it('saves the executed query with its offset and page size', async () => {
    api.history.save.mockResolvedValue(ok({ requestId: 'req_histsave002', warnings: [], historyId: 'histlocal002', removed: true }));
    await runFirst(searchResult({ ids: ['1', '2'], count: 45 }));
    api.search.run.mockResolvedValueOnce(ok(searchResult({ requestId: 'req_search_000009', ids: ['3'], count: 45, retstart: 20 })));
    fireEvent.click(next());
    await screen.findByText('Showing 21-21 of 45');
    fireEvent.change(termBox(), { target: { value: 'unsaved edit' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save query to history' }));
    await waitFor(() => expect(api.history.save).toHaveBeenCalledTimes(1));
    expect(api.history.save.mock.calls[0][0].payload.entry.request.params).toEqual({ term: 'asthma', retmax: 20, retstart: 20 });
  });

  it('replays a saved search with its term, offset, and a page size that is not one of the four sizes', async () => {
    useUiStore.getState().navigate('search', { db: 'pubmed', params: { term: 'asthma', retmax: 7, retstart: 14, sort: 'Title' } });
    api.search.run.mockResolvedValue(ok(searchResult({ ids: ['1'], count: 40, retstart: 14 })));
    render(<SearchView />);
    await waitFor(() => expect(termBox()).toHaveValue('asthma'));
    const size = screen.getByRole('combobox', { name: /Results per page/ }) as HTMLSelectElement;
    expect(size).toHaveValue('7');
    expect(Array.from(size.options).map((o) => o.value)).toEqual(['7', '10', '20', '50', '100']);
    // A retired sort stays selectable for the replay, marked as ignored by NCBI.
    const sort = screen.getByRole('combobox', { name: /^Sort/ }) as HTMLSelectElement;
    expect(sort).toHaveValue('Title');
    expect(sort.selectedOptions[0].textContent).toBe('Title (ignored by NCBI)');

    submitFrom(runButton());
    await screen.findByText('Showing 15-15 of 40');
    expect(api.search.run.mock.calls[0][0].payload).toEqual({ db: 'pubmed', term: 'asthma', retmax: 7, retstart: 14, sort: 'Title' });
  });

  it('forgets a replayed offset when the term changes', async () => {
    useUiStore.getState().navigate('search', { db: 'pubmed', params: { term: 'asthma', retmax: 20, retstart: 40 } });
    api.search.run.mockResolvedValue(ok(searchResult({ count: 3 })));
    render(<SearchView />);
    await waitFor(() => expect(termBox()).toHaveValue('asthma'));
    fireEvent.change(termBox(), { target: { value: 'asthma attacks' } });
    submitFrom(runButton());
    await waitFor(() => expect(api.search.run).toHaveBeenCalledTimes(1));
    expect(api.search.run.mock.calls[0][0].payload.retstart).toBe(0);
  });

  it('shows NCBI warnings from the result', async () => {
    await runFirst(searchResult({ ids: ['1'], count: 1, warnings: ["NCBI: Unknown sort schema 'journal' ignored"] }));
    expect(screen.getByText("NCBI: Unknown sort schema 'journal' ignored")).toBeInTheDocument();
  });
});
