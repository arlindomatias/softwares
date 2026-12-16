// @vitest-environment jsdom
// Settings & Diagnostics view: settings load/save/reset, field validation,
// masked secret inputs that are never redisplayed, and the diagnostics
// report with redacted paths.

import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type { IpcResult } from '../../../src/shared/errors';
import { SettingsView } from '../../../src/renderer/views/SettingsView';
import { useUiStore } from '../../../src/renderer/stores/uiStore';
import { resetRendererState } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { appSettings, diagnosticsReport, secretStatus } from './helpers/fixtures';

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

async function renderLoaded(): Promise<void> {
  api.settings.get.mockResolvedValue(ok(appSettings()));
  api.secrets.status.mockResolvedValue(ok(secretStatus()));
  render(<SettingsView />);
  await screen.findByDisplayValue('30000');
}

describe('SettingsView', () => {
  it('loads and displays the current settings', async () => {
    await renderLoaded();

    expect(screen.getByDisplayValue('30000')).toBeInTheDocument();
    expect(screen.getByDisplayValue('8388608')).toBeInTheDocument();
    expect(screen.getByDisplayValue('1000')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save settings' })).toBeEnabled();
  });

  it('validates numeric ranges before saving', async () => {
    await renderLoaded();

    const timeout = screen.getByLabelText(/^Timeout/);
    fireEvent.change(timeout, { target: { value: '5' } });
    fireEvent.blur(timeout);

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Timeout must be between 1000 and 300000.',
    );
    expect(screen.getByRole('button', { name: 'Save settings' })).toBeDisabled();
    expect(api.settings.update).not.toHaveBeenCalled();
  });

  it('saves updated settings and shows a notice', async () => {
    await renderLoaded();
    api.settings.update.mockResolvedValue(ok(appSettings({ timeoutMs: 45_000 })));

    fireEvent.change(screen.getByLabelText(/^Timeout/), { target: { value: '45000' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save settings' }));

    await waitFor(() => expect(api.settings.update).toHaveBeenCalledTimes(1));
    const payload = api.settings.update.mock.calls[0][0].payload;
    expect(payload).toEqual({
      binaryPath: null,
      binaryDirectory: null,
      allowWindowsScriptWrappers: true,
      timeoutMs: 45_000,
      stdoutLimitBytes: 8_388_608,
      stderrLimitBytes: 1_048_576,
      maxRows: 1_000,
      defaultFetchFormat: 'xml',
      theme: 'system',
    });
    await waitFor(() => expect(useUiStore.getState().notice).toBe('Settings saved.'));
    expect(screen.getByDisplayValue('45000')).toBeInTheDocument();
  });

  it('masks secrets and never redisplayed them after saving', async () => {
    await renderLoaded();
    api.secrets.set.mockResolvedValue(ok(secretStatus({ apiKeyPresent: true, emailPresent: true })));

    const apiKey = screen.getByLabelText('API key');
    expect(apiKey).toHaveAttribute('type', 'password');
    fireEvent.change(apiKey, { target: { value: 'super-secret-key' } });
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'user@example.org' } });

    fireEvent.click(screen.getByRole('button', { name: 'Save secrets' }));

    await waitFor(() => expect(api.secrets.set).toHaveBeenCalledTimes(1));
    expect(api.secrets.set.mock.calls[0][0].payload).toEqual({
      apiKey: 'super-secret-key',
      email: 'user@example.org',
    });

    // Inputs are cleared and the secret value is not rendered anywhere.
    expect(await screen.findByText(/API key: saved/)).toBeInTheDocument();
    expect(screen.getByText(/Email: saved/)).toBeInTheDocument();
    expect(screen.getByLabelText('API key')).toHaveValue('');
    expect(screen.getByLabelText('Email')).toHaveValue('');
    expect(screen.queryAllByText(/super-secret-key/)).toHaveLength(0);
    expect(screen.queryAllByDisplayValue('super-secret-key')).toHaveLength(0);
    expect(screen.queryAllByDisplayValue('user@example.org')).toHaveLength(0);
  });

  it('requires a value before saving secrets', async () => {
    await renderLoaded();

    fireEvent.click(screen.getByRole('button', { name: 'Save secrets' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Enter an API key or an email address to save.',
    );
    expect(api.secrets.set).not.toHaveBeenCalled();
  });

  it('clears secrets only after confirmation', async () => {
    api.settings.get.mockResolvedValue(ok(appSettings()));
    api.secrets.status.mockResolvedValue(ok(secretStatus({ apiKeyPresent: true })));
    api.secrets.clear.mockResolvedValue(ok(secretStatus()));
    render(<SettingsView />);
    expect(await screen.findByText(/API key: saved/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Clear secrets…' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Clear secrets' }));

    await waitFor(() => expect(api.secrets.clear).toHaveBeenCalledTimes(1));
    expect(await screen.findByText(/API key: not set/)).toBeInTheDocument();
  });

  it('resets settings only after confirmation', async () => {
    await renderLoaded();
    api.settings.reset.mockResolvedValue(ok(appSettings()));

    fireEvent.click(screen.getByRole('button', { name: 'Reset to defaults…' }));
    const dialog = screen.getByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Reset settings' }));

    await waitFor(() => expect(api.settings.reset).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(useUiStore.getState().notice).toBe('Settings reset to defaults.'));
  });

  it('runs diagnostics and lists discovered binaries', async () => {
    await renderLoaded();
    api.diagnostics.run.mockResolvedValue(ok(diagnosticsReport()));

    fireEvent.click(screen.getByRole('button', { name: 'Run diagnostics' }));

    expect(await screen.findByText('Discovered binaries')).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'esearch' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'esummary' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'yes' })).toBeInTheDocument();
    expect(screen.getByRole('cell', { name: 'no' })).toBeInTheDocument();
  });

  it('renders diagnostics issues as warnings', async () => {
    await renderLoaded();
    api.diagnostics.run.mockResolvedValue(
      ok(
        diagnosticsReport({
          issues: [
            {
              code: 'BINARY_NOT_FOUND',
              message: 'esearch was not found.',
              hint: 'Install Entrez Direct or set the binary path.',
            },
          ],
        }),
      ),
    );

    fireEvent.click(screen.getByRole('button', { name: 'Run diagnostics' }));

    const warning = await screen.findByText('Issues (1)');
    expect(warning).toBeInTheDocument();
    expect(screen.getByText(/esearch was not found\./)).toBeInTheDocument();
    expect(screen.getByText(/Install Entrez Direct or set the binary path\./)).toBeInTheDocument();
  });

  it('surfaces a settings load failure', async () => {
    api.settings.get.mockResolvedValue({
      ok: false,
      error: {
        code: 'STORAGE_ERROR',
        message: 'Settings file unreadable.',
        stage: 'storage',
        retryable: true,
        correlationId: 'req_err0000001',
      },
    });
    render(<SettingsView />);

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('STORAGE_ERROR');
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
  });
});
