// @vitest-environment jsdom
// History view: listing NCBI sessions and local entries, replay/recall,
// delete and clear confirmations, raw snapshots, filters, and JSON
// export/import dialogs.

import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { HistoryExportDocumentV1 } from '../../../src/shared/export';
import { HistoryView } from '../../../src/renderer/views/HistoryView';
import { useUiStore } from '../../../src/renderer/stores/uiStore';
import { useHistoryStore } from '../../../src/renderer/stores/historyStore';
import { resetRendererState } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { historyList, localEntry, ncbiEntry, TEST_ISO_DATE } from './helpers/fixtures';

let api: MockApi;

beforeEach(() => {
  api = resetRendererState();
});

afterEach(() => {
  cleanup();
});

describe('HistoryView', () => {
  it('lists NCBI sessions and local entries after loading', async () => {
    api.history.list.mockResolvedValue({
      ok: true,
      data: historyList([ncbiEntry(), localEntry()]),
    });
    render(<HistoryView />);

    expect(await screen.findByText('Asthma search')).toBeInTheDocument();
    expect(screen.getByText('Search pubmed: asthma')).toBeInTheDocument();
    expect(screen.getByText('NCBI session')).toBeInTheDocument();
    expect(screen.getByText('Local', { selector: '.badge' })).toBeInTheDocument();
  });

  it('shows an empty state when there is no history', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([]) });
    render(<HistoryView />);

    expect(
      await screen.findByText(
        'No history entries yet. Save a search or run a command with history enabled.',
      ),
    ).toBeInTheDocument();
  });

  it('shows a backend error with a retry action', async () => {
    api.history.list.mockResolvedValue({
      ok: false,
      error: {
        code: 'STORAGE_ERROR',
        message: 'History index unreadable.',
        stage: 'storage',
        retryable: true,
        correlationId: 'req_err0000001',
      },
    });
    render(<HistoryView />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('STORAGE_ERROR');

    api.history.list.mockResolvedValue({ ok: true, data: historyList([localEntry()]) });
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('Search pubmed: asthma')).toBeInTheDocument();
  });

  it('filters entries by kind', async () => {
    api.history.list.mockResolvedValue({
      ok: true,
      data: historyList([ncbiEntry(), localEntry()]),
    });
    render(<HistoryView />);
    expect(await screen.findByText('Asthma search')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Local' }));
    expect(screen.queryByText('Asthma search')).not.toBeInTheDocument();
    expect(screen.getByText('Search pubmed: asthma')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'All' }));
    expect(screen.getByText('Asthma search')).toBeInTheDocument();
  });

  it('recalls a local search entry into the search view', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([localEntry()]) });
    render(<HistoryView />);
    expect(await screen.findByText('Search pubmed: asthma')).toBeInTheDocument();

    const entryCard = screen.getByLabelText('History entry: Search pubmed: asthma');
    fireEvent.click(within(entryCard).getByRole('button', { name: 'Recall' }));

    const state = useUiStore.getState();
    expect(state.activeView).toBe('search');
    expect(state.draft?.params).toMatchObject({ term: 'asthma', retmax: 20 });
    expect(state.draft?.db).toBe('pubmed');
    await waitFor(() => expect(api.history.touch).toHaveBeenCalledTimes(1));
  });

  it('reuses an NCBI session in the summary view', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([ncbiEntry()]) });
    render(<HistoryView />);
    expect(await screen.findByText('Asthma search')).toBeInTheDocument();

    const entryCard = screen.getByLabelText('History entry: Asthma search');
    fireEvent.click(within(entryCard).getByRole('button', { name: 'Use in Summary' }));

    const state = useUiStore.getState();
    expect(state.activeView).toBe('summary');
    expect(state.draft?.webEnv).toBe(ncbiEntry().webEnv);
    expect(state.draft?.queryKey).toBe(1);
  });

  it('deletes a local entry only after confirmation', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([localEntry()]) });
    api.history.delete.mockResolvedValue({
      ok: true,
      data: { requestId: 'req_histdel0001', warnings: [], historyId: 'histlocal001', removed: true },
    });
    render(<HistoryView />);
    expect(await screen.findByText('Search pubmed: asthma')).toBeInTheDocument();

    const entryCard = screen.getByLabelText('History entry: Search pubmed: asthma');
    fireEvent.click(within(entryCard).getByRole('button', { name: 'Delete' }));

    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveTextContent('This cannot be undone.');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(api.history.delete).not.toHaveBeenCalled();
    expect(screen.getByText('Search pubmed: asthma')).toBeInTheDocument();

    fireEvent.click(within(entryCard).getByRole('button', { name: 'Delete' }));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete entry' }));

    await waitFor(() => expect(api.history.delete).toHaveBeenCalledTimes(1));
    expect(await screen.queryByText('Search pubmed: asthma')).not.toBeInTheDocument();
    expect(useHistoryStore.getState().entries).toHaveLength(0);
  });

  it('keeps the entry when the backend delete fails', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([localEntry()]) });
    api.history.delete.mockResolvedValue({
      ok: false,
      error: {
        code: 'STORAGE_ERROR',
        message: 'Delete failed.',
        stage: 'storage',
        retryable: false,
        correlationId: 'req_err0000001',
      },
    });
    render(<HistoryView />);
    expect(await screen.findByText('Search pubmed: asthma')).toBeInTheDocument();

    const entryCard = screen.getByLabelText('History entry: Search pubmed: asthma');
    fireEvent.click(within(entryCard).getByRole('button', { name: 'Delete' }));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete entry' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('STORAGE_ERROR');
    expect(screen.getByText('Search pubmed: asthma')).toBeInTheDocument();
  });

  it('clears local entries only after confirmation', async () => {
    api.history.list.mockResolvedValue({
      ok: true,
      data: historyList([ncbiEntry(), localEntry()]),
    });
    api.history.clearLocal.mockResolvedValue({
      ok: true,
      data: { requestId: 'req_histclr0001', warnings: [], historyId: 'histlocal001', removed: true },
    });
    render(<HistoryView />);
    expect(await screen.findByText('Search pubmed: asthma')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Clear local history' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Clear local history' }));

    await waitFor(() => expect(api.history.clearLocal).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByText('Search pubmed: asthma')).not.toBeInTheDocument());
    // The NCBI session survives.
    expect(screen.getByText('Asthma search')).toBeInTheDocument();
    expect(useHistoryStore.getState().entries).toHaveLength(1);
  });

  it('shows a raw snapshot on demand', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([localEntry()]) });
    api.history.getRaw.mockResolvedValue({
      ok: true,
      data: {
        requestId: 'req_histraw0001',
        warnings: [],
        raw: { stdout: '<eSearchResult/>', stderr: '', stdoutTruncated: false, stderrTruncated: false },
      },
    });
    render(<HistoryView />);
    expect(await screen.findByText('Search pubmed: asthma')).toBeInTheDocument();

    const entryCard = screen.getByLabelText('History entry: Search pubmed: asthma');
    fireEvent.click(within(entryCard).getByRole('button', { name: 'View raw' }));

    expect(await screen.findByText(/Raw snapshot —/)).toBeInTheDocument();
    expect(screen.getByTestId('raw-stdout')).toHaveTextContent('<eSearchResult/>');
    expect(api.history.getRaw).toHaveBeenCalledTimes(1);
  });

  it('exports local history as JSON for manual copy', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([localEntry()]) });
    const document: HistoryExportDocumentV1 = {
      kind: 'entrez-gui-history',
      schemaVersion: 1,
      exportedAt: TEST_ISO_DATE,
      entries: [localEntry()],
    };
    api.history.exportDocument.mockResolvedValue({ ok: true, data: document });
    render(<HistoryView />);
    expect(await screen.findByText('Search pubmed: asthma')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Export…' }));

    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByRole('textbox')).toHaveValue(JSON.stringify(document, null, 2));
  });

  it('rejects an import document that is not valid JSON', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([]) });
    render(<HistoryView />);
    expect(
      await screen.findByText(
        'No history entries yet. Save a search or run a command with history enabled.',
      ),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Import…' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.change(within(dialog).getByRole('textbox'), { target: { value: '{oops' } });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Import (merge)' }));

    expect(await within(dialog).findByRole('alert')).toHaveTextContent(
      'The text is not valid JSON.',
    );
    expect(api.history.importDocument).not.toHaveBeenCalled();
  });

  it('imports a valid history document', async () => {
    api.history.list.mockResolvedValue({ ok: true, data: historyList([]) });
    const document: HistoryExportDocumentV1 = {
      kind: 'entrez-gui-history',
      schemaVersion: 1,
      exportedAt: TEST_ISO_DATE,
      entries: [localEntry()],
    };
    api.history.importDocument.mockResolvedValue({
      ok: true,
      data: { requestId: 'req_histimp0001', warnings: [], entries: document.entries },
    });
    render(<HistoryView />);
    expect(
      await screen.findByText(
        'No history entries yet. Save a search or run a command with history enabled.',
      ),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Import…' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.change(within(dialog).getByRole('textbox'), {
      target: { value: JSON.stringify(document) },
    });
    fireEvent.click(within(dialog).getByRole('button', { name: 'Import (merge)' }));

    expect(await screen.findByText('Search pubmed: asthma')).toBeInTheDocument();
    expect(api.history.importDocument).toHaveBeenCalledTimes(1);
    expect(useUiStore.getState().notice).toBe('History imported.');
  });
});
