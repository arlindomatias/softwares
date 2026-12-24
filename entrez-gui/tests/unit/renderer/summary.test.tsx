// @vitest-environment jsdom
// Summary view: IDs/history input validation, structured row rendering with
// selection, backend errors, empty states, and fetch follow-up.

import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import type { IpcResult } from '../../../src/shared/errors';
import { SummaryView } from '../../../src/renderer/views/SummaryView';
import { useUiStore } from '../../../src/renderer/stores/uiStore';
import { resetRendererState, submitFrom } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { normalizedError, summaryResult } from './helpers/fixtures';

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

describe('SummaryView', () => {
  it('shows an empty state before any summary runs', () => {
    render(<SummaryView />);
    expect(screen.getByText('Run a summary to see structured rows here.')).toBeInTheDocument();
  });

  it('requires at least one ID before submitting', () => {
    render(<SummaryView />);
    const submit = screen.getByRole('button', { name: 'Run summary' });
    expect(submit).toBeDisabled();

    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111, 222' },
    });
    expect(submit).toBeEnabled();
  });

  it('flags a non-numeric ID token', () => {
    render(<SummaryView />);
    const ids = screen.getByRole('textbox', { name: /^IDs/ });
    fireEvent.change(ids, { target: { value: 'not-an-id!' } });
    fireEvent.blur(ids);

    expect(screen.getByRole('alert')).toHaveTextContent('Invalid ID token: not-an-id!');
    expect(screen.getByRole('button', { name: 'Run summary' })).toBeDisabled();
    expect(api.summary.run).not.toHaveBeenCalled();
  });

  it('runs the summary with explicit IDs and renders structured rows', async () => {
    api.summary.run.mockResolvedValue(ok(summaryResult()));
    render(<SummaryView />);

    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111\n222' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run summary' }));

    expect(await screen.findByText('Asthma study')).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Second article' })).toBeInTheDocument();
    const countLine = screen.getByText(/rows for pubmed/);
    expect(countLine).toHaveTextContent('2 of 2 rows for pubmed');

    const payload = api.summary.run.mock.calls[0][0].payload;
    expect(payload).toEqual({ db: 'pubmed', ids: ['111', '222'], retmax: 20, retstart: 0 });
  });

  it('shows a backend error banner', async () => {
    api.summary.run.mockResolvedValue({
      ok: false,
      error: normalizedError('UPSTREAM_ERROR', { retryable: false, stage: 'pipeline' }),
    });
    render(<SummaryView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run summary' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('UPSTREAM_ERROR');
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
    // Input is preserved for correction.
    expect(screen.getByRole('textbox', { name: /^IDs/ })).toHaveValue('111');
  });

  it('reports an empty result set', async () => {
    api.summary.run.mockResolvedValue(ok(summaryResult({ rows: [], totalRows: 0 })));
    render(<SummaryView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run summary' }));

    expect(await screen.findByText('No summary rows were returned.')).toBeInTheDocument();
  });

  it('hands selected rows to the fetch view', async () => {
    api.summary.run.mockResolvedValue(ok(summaryResult()));
    render(<SummaryView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run summary' }));
    expect(await screen.findByText('Asthma study')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Select row 111' }));
    fireEvent.click(screen.getByRole('button', { name: /Fetch selected/ }));

    const state = useUiStore.getState();
    expect(state.activeView).toBe('fetch');
    expect(state.draft?.ids).toEqual(['111']);
  });

  it('shows the uid column once and hides Id when it equals the uid in every row', async () => {
    api.summary.run.mockResolvedValue(
      ok(
        summaryResult({
          rows: [
            { uid: '111', fields: { uid: '111', Id: '111', title: 'Asthma study' } },
            { uid: '222', fields: { uid: '222', Id: '222', title: 'Second article' } },
          ],
        }),
      ),
    );
    render(<SummaryView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), { target: { value: '111\n222' } });
    submitFrom(screen.getByRole('button', { name: 'Run summary' }));
    expect(await screen.findByText('Asthma study')).toBeInTheDocument();

    const headers = screen.getAllByRole('columnheader').map((h) => h.textContent);
    expect(headers.filter((h) => h === 'uid')).toHaveLength(1);
    expect(headers).not.toContain('Id');
    expect(headers).toContain('title');
  });

  it('keeps Id when it differs from the uid in any row', async () => {
    api.summary.run.mockResolvedValue(
      ok(
        summaryResult({
          rows: [
            { uid: '111', fields: { uid: '111', Id: '111', title: 'A' } },
            { uid: '222', fields: { uid: '222', Id: '999', title: 'B' } },
          ],
        }),
      ),
    );
    render(<SummaryView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), { target: { value: '111\n222' } });
    submitFrom(screen.getByRole('button', { name: 'Run summary' }));
    expect(await screen.findByText('999')).toBeInTheDocument();
    expect(screen.getAllByRole('columnheader').map((h) => h.textContent)).toContain('Id');
  });

  it('shows authors as readable text, not JSON', async () => {
    api.summary.run.mockResolvedValue(
      ok(
        summaryResult({
          rows: [
            {
              uid: '111',
              fields: {
                uid: '111',
                title: 'Asthma study',
                Authors: {
                  Author: [
                    { Name: 'Yao J', AuthType: 'Author', ClusterID: '' },
                    { Name: 'Eyamie J', AuthType: 'Author', ClusterID: '' },
                    { Name: 'Henderson SB', AuthType: 'Author', ClusterID: '' },
                  ],
                },
              },
            },
            { uid: '222', fields: { uid: '222', title: 'Odd', Authors: { Author: { Name: 'Solo A' } } } },
            { uid: '333', fields: { uid: '333', title: 'Unexpected', Authors: { Other: 'x' } } },
          ],
        }),
      ),
    );
    render(<SummaryView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), { target: { value: '111' } });
    submitFrom(screen.getByRole('button', { name: 'Run summary' }));

    expect(await screen.findByRole('cell', { name: 'Yao J, Eyamie J, Henderson SB' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'Solo A' })).toBeInTheDocument();
    // An unexpected shape keeps today's rendering.
    expect(screen.getByRole('cell', { name: '{"Other":"x"}' })).toBeInTheDocument();
    expect(screen.queryByText(/"AuthType"/)).not.toBeInTheDocument();
  });
});
