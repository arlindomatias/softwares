// @vitest-environment jsdom
// Fetch view: validation, XML tree/table/raw toggle, escaping of raw output,
// export flow, backend errors, and empty states.

import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import type { IpcResult } from '../../../src/shared/errors';
import { FetchView } from '../../../src/renderer/views/FetchView';
import { resetRendererState, submitFrom } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { fetchResult, normalizedError, raw } from './helpers/fixtures';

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

describe('FetchView', () => {
  it('shows an empty state before any fetch runs', () => {
    render(<FetchView />);
    expect(screen.getByText('Run a fetch to see output here.')).toBeInTheDocument();
  });

  it('requires IDs before submitting', () => {
    render(<FetchView />);
    const submit = screen.getByRole('button', { name: 'Run fetch' });
    expect(submit).toBeDisabled();

    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    expect(submit).toBeEnabled();
  });

  it('runs the fetch with the selected format and shows the parsed tree', async () => {
    api.fetch.run.mockResolvedValue(ok(fetchResult()));
    render(<FetchView />);

    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    fireEvent.change(screen.getByLabelText(/^Output format/), { target: { value: 'xml' } });
    submitFrom(screen.getByRole('button', { name: 'Run fetch' }));

    expect(await screen.findByText('PubmedArticleSet')).toBeInTheDocument();
    expect(screen.getByText('PubmedArticle')).toBeInTheDocument();

    const payload = api.fetch.run.mock.calls[0][0].payload;
    expect(payload).toEqual({ db: 'pubmed', ids: ['111'], format: 'xml', retmax: 20, retstart: 0 });
  });

  it('toggles between tree, table, and raw views', async () => {
    api.fetch.run.mockResolvedValue(ok(fetchResult()));
    render(<FetchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run fetch' }));
    expect(await screen.findByText('PubmedArticleSet')).toBeInTheDocument();

    // Table: fallback rows from the result records.
    fireEvent.click(screen.getByRole('button', { name: 'Table' }));
    expect(screen.getByRole('cell', { name: 'Asthma study' })).toBeInTheDocument();

    // Raw: captured stdout as inert text.
    fireEvent.click(screen.getByRole('button', { name: 'Raw' }));
    expect(screen.getByTestId('raw-output')).toHaveTextContent(
      '<PubmedArticleSet><PubmedArticle /></PubmedArticleSet>',
    );

    // Back to the tree.
    fireEvent.click(screen.getByRole('button', { name: 'Tree' }));
    expect(screen.getByText('PubmedArticleSet')).toBeInTheDocument();
  });

  it('renders script-like raw output as inert text', async () => {
    api.fetch.run.mockResolvedValue(
      ok(fetchResult({ raw: raw({ stdout: '<script>window.__pwned = true</script>' }) })),
    );
    render(<FetchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run fetch' }));

    expect(await screen.findByText('PubmedArticleSet')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Raw' }));

    expect(document.querySelector('script')).toBeNull();
    expect((window as unknown as Record<string, unknown>).__pwned).toBeUndefined();
    expect(screen.getByTestId('raw-output')).toHaveTextContent(
      '<script>window.__pwned = true</script>',
    );
  });

  it('exports the result through the native save dialog', async () => {
    api.fetch.run.mockResolvedValue(ok(fetchResult()));
    api.export.save.mockResolvedValue(
      ok({
        requestId: 'req_export00001',
        warnings: [],
        path: '/tmp/entrez-fetch-pubmed.txt',
        bytesWritten: 128,
        cancelled: false,
      }),
    );
    render(<FetchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run fetch' }));
    expect(await screen.findByText('PubmedArticleSet')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Save export…' }));

    expect(await screen.findByText(/Saved 128 bytes to/)).toBeInTheDocument();
    const payload = api.export.save.mock.calls[0][0].payload;
    expect(payload).toEqual({
      source: { kind: 'result', resultId: 'req_fetch_000001' },
      format: 'txt',
      defaultFilename: 'entrez-fetch-pubmed',
      includeStderr: false,
    });
  });

  it('shows a backend error banner and preserves input', async () => {
    api.fetch.run.mockResolvedValue({
      ok: false,
      error: normalizedError('UPSTREAM_ERROR', { retryable: true, stage: 'pipeline' }),
    });
    render(<FetchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), {
      target: { value: '111' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run fetch' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('UPSTREAM_ERROR');
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: /^IDs/ })).toHaveValue('111');
  });
});
