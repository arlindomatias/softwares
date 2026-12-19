// @vitest-environment jsdom
// Free Command view: safety notice, dry-run preview, positional rejection
// display for shell syntax, successful execution with tree/raw output,
// history save, and newline validation.

import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import type { IpcResult } from '../../../src/shared/errors';
import { FreeCommandView } from '../../../src/renderer/views/FreeCommandView';
import { useUiStore } from '../../../src/renderer/stores/uiStore';
import { resetRendererState, submitFrom } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { freeExecutedResult, freePreview, normalizedError } from './helpers/fixtures';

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

describe('FreeCommandView', () => {
  it('shows the allowlist safety notice and an empty state', () => {
    render(<FreeCommandView />);
    const note = screen.getByRole('note');
    expect(note).toHaveTextContent('only allowlisted Entrez Direct pipelines are accepted');
    expect(note).toHaveTextContent('Shell syntax');
    expect(
      screen.getByText('Write a pipeline or pick a preset, preview it, then run it.'),
    ).toBeInTheDocument();
  });

  it('previews a pipeline without executing it', async () => {
    api.free.preview.mockResolvedValue(ok(freePreview()));
    render(<FreeCommandView />);

    fireEvent.click(screen.getByRole('button', { name: 'Preview (dry run)' }));

    expect(await screen.findByText('Command preview')).toBeInTheDocument();
    expect(screen.getByText('esearch', { selector: '.stage-tool' })).toBeInTheDocument();
    expect(screen.getByText('esearch -db pubmed -query asthma -retmax 20')).toBeInTheDocument();
    expect(api.free.run).not.toHaveBeenCalled();
    expect(api.free.preview.mock.calls[0][0].payload.text).toContain('esearch -db pubmed');
  });

  it('runs a preset pipeline and renders execution metadata plus tree output', async () => {
    api.free.run.mockResolvedValue(ok(freeExecutedResult()));
    render(<FreeCommandView />);

    submitFrom(screen.getByRole('button', { name: 'Run pipeline' }));

    expect(await screen.findByText('PubmedArticleSet')).toBeInTheDocument();
    expect(screen.getByText('Duration')).toBeInTheDocument();
    const payload = api.free.run.mock.calls[0][0].payload;
    expect(payload).toEqual({
      text: 'esearch -db pubmed -query asthma | efetch -format uid -start 1 -stop 20 | esummary -db pubmed',
    });
    expect(api.free.run.mock.calls[0][0].requestId).toMatch(/^[A-Za-z0-9_-]{8,64}$/);
  });

  it('displays positional details when shell syntax is rejected', async () => {
    api.free.run.mockResolvedValue({
      ok: false,
      error: normalizedError('INVALID_FREE_COMMAND', {
        stage: 'validation',
        details: { reason: 'SHELL_METACHARACTER', position: 42, column: 43, token: '&&' },
      }),
    });
    render(<FreeCommandView />);

    fireEvent.change(screen.getByRole('textbox', { name: /^Pipeline/ }), {
      target: { value: 'esearch -db pubmed -query a && esummary' },
    });
    submitFrom(screen.getByRole('button', { name: 'Run pipeline' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('INVALID_FREE_COMMAND');
    expect(alert).toHaveTextContent(
      'shell metacharacter at position 42 (column 43) near token "&&"',
    );
    expect(alert).toHaveTextContent('Correlation ID: req_err0000001');
  });

  it('blocks a pipeline containing a newline before it reaches the bridge', () => {
    render(<FreeCommandView />);

    fireEvent.change(screen.getByRole('textbox', { name: /^Pipeline/ }), {
      target: { value: 'esearch -db pubmed -query a\nesummary -db pubmed' },
    });

    expect(screen.getByRole('alert')).toHaveTextContent(
      'free command must not contain newline, carriage return, or NUL',
    );
    expect(screen.getByRole('button', { name: 'Run pipeline' })).toBeDisabled();
    expect(api.free.run).not.toHaveBeenCalled();
    expect(api.free.preview).not.toHaveBeenCalled();
  });

  it('shows a preview error without executing anything', async () => {
    api.free.preview.mockResolvedValue({
      ok: false,
      error: normalizedError('FORBIDDEN_EXECUTABLE', {
        stage: 'validation',
        details: { reason: 'UNKNOWN_EXECUTABLE', position: 0, column: 1, token: 'sh' },
      }),
    });
    render(<FreeCommandView />);

    fireEvent.click(screen.getByRole('button', { name: 'Preview (dry run)' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('FORBIDDEN_EXECUTABLE');
    expect(api.free.run).not.toHaveBeenCalled();
  });

  it('offers a tree/raw toggle for XML output', async () => {
    api.free.run.mockResolvedValue(ok(freeExecutedResult()));
    render(<FreeCommandView />);
    submitFrom(screen.getByRole('button', { name: 'Run pipeline' }));
    expect(await screen.findByText('PubmedArticleSet')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Raw' }));
    expect(screen.getByTestId('raw-output')).toHaveTextContent('<eSearchResult>');
  });

  it('saves an executed pipeline to local history', async () => {
    api.free.run.mockResolvedValue(ok(freeExecutedResult()));
    api.history.save.mockResolvedValue(
      ok({ requestId: 'req_histsave001', warnings: [], historyId: 'histlocal001', removed: true }),
    );
    render(<FreeCommandView />);
    submitFrom(screen.getByRole('button', { name: 'Run pipeline' }));
    expect(await screen.findByText('PubmedArticleSet')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Save command to history' }));

    await waitFor(() => expect(api.history.save).toHaveBeenCalledTimes(1));
    const payload = api.history.save.mock.calls[0][0].payload;
    expect(payload.entry.operation).toBe('free');
    expect(payload.entry.request.params.text).toContain('esearch -db pubmed');
    await waitFor(() =>
      expect(useUiStore.getState().notice).toBe('Pipeline saved to local history.'),
    );
  });

  it('loads a recalled pipeline draft from history', () => {
    render(<FreeCommandView />);
    act(() => {
      useUiStore.getState().navigate('free', { params: { text: 'einfo -db pubmed' } });
    });
    expect(screen.getByRole('textbox', { name: /^Pipeline/ })).toHaveValue('einfo -db pubmed');
  });
});
