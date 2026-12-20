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

  async function runFetch(result: ReturnType<typeof fetchResult>): Promise<void> {
    api.fetch.run.mockResolvedValue(ok(result));
    render(<FetchView />);
    fireEvent.change(screen.getByRole('textbox', { name: /^IDs/ }), { target: { value: '111' } });
    submitFrom(screen.getByRole('button', { name: 'Run fetch' }));
    await screen.findByLabelText('Fetch result');
  }

  it('counts the records of a raw FASTA result instead of the display rows', async () => {
    await runFetch(
      fetchResult({
        format: 'fasta',
        raw: raw({ stdout: '>a\nAC\n>b\nGT\n' }),
        parser: { schema: 'fasta', view: { kind: 'raw', format: 'fasta', preview: '>a\nAC\n>b\nGT\n' }, recordCount: 2, warnings: [] },
        records: [{ raw: '>a\nAC\n>b\nGT\n' }],
        totalRecords: 2,
      }),
    );
    expect(screen.getByText(/records · format fasta/)).toHaveTextContent('2 records · format fasta · schema fasta');
    expect(screen.queryByText(/1 of 2/)).not.toBeInTheDocument();
  });

  it('counts GenBank records and uses the singular for one', async () => {
    await runFetch(
      fetchResult({
        format: 'gb',
        parser: { schema: 'genbank', view: { kind: 'raw', format: 'genbank', preview: 'LOCUS A\n//\n' }, recordCount: 1, warnings: [] },
        records: [{ raw: 'LOCUS A\n//\n' }],
        totalRecords: 1,
      }),
    );
    expect(screen.getByText(/record · format gb/)).toHaveTextContent('1 record · format gb · schema genbank');
  });

  it('does not claim a count for plain text formats', async () => {
    await runFetch(
      fetchResult({
        format: 'abstract',
        raw: raw({ stdout: '1. Title\n\nAbstract text.\n' }),
        parser: { schema: 'text', view: { kind: 'raw', format: 'text', preview: '1. Title' }, recordCount: 1, warnings: [] },
        records: [{ raw: '1. Title' }],
        totalRecords: 1,
      }),
    );
    const line = document.querySelector('.result-count');
    expect(line).toHaveTextContent('format abstract · schema text');
    expect(line?.textContent).not.toMatch(/record/);
  });

  it('keeps "N of M" for table formats', async () => {
    await runFetch(
      fetchResult({
        format: 'xml',
        parser: { schema: 'efetch-pubmed', view: { kind: 'table', table: { columns: ['pmid'], rows: [{ pmid: '1' }, { pmid: '2' }], truncated: false } }, recordCount: 2, warnings: [] },
        records: [{ pmid: '1' }, { pmid: '2' }],
        totalRecords: 2,
      }),
    );
    expect(screen.getByText(/of 2 records/)).toHaveTextContent('2 of 2 records · format xml · schema efetch-pubmed');
  });

  it('shows a warning and an empty state, not a fake record, when NCBI returned no records', async () => {
    await runFetch(
      fetchResult({
        format: 'abstract',
        warnings: ['NCBI returned no records for this request. Check the IDs and the database.'],
        raw: raw({ stdout: '1. \n' }),
        parser: { schema: 'text', view: { kind: 'raw', format: 'text', preview: '1. \n' }, recordCount: 0, warnings: [] },
        records: [],
        totalRecords: 0,
      }),
    );
    expect(screen.getByText('NCBI returned no records for this request. Check the IDs and the database.')).toBeInTheDocument();
    expect(screen.getByText('No records were returned.')).toBeInTheDocument();
    expect(document.querySelector('.result-count')).toHaveTextContent('0 records · format abstract · schema text');
    expect(screen.queryByRole('group', { name: 'Output view' })).not.toBeInTheDocument();
    expect(screen.queryByTestId('raw-output')).not.toBeInTheDocument();
  });

  it('shows readable authors in a docsum table', async () => {
    await runFetch(
      fetchResult({
        format: 'docsum',
        parser: {
          schema: 'esummary',
          view: {
            kind: 'table',
            table: {
              columns: ['uid', 'Authors'],
              rows: [{ uid: '1', Authors: { Author: [{ Name: 'Yao J', AuthType: 'Author' }, { Name: 'Eyamie J', AuthType: 'Author' }] } }],
              truncated: false,
            },
          },
          recordCount: 1,
          warnings: [],
        },
        records: [{ uid: '1' }],
        totalRecords: 1,
      }),
    );
    expect(screen.getByRole('cell', { name: 'Yao J, Eyamie J' })).toBeInTheDocument();
  });
});
