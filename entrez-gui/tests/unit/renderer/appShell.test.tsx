// @vitest-environment jsdom
// App shell: status header, view navigation, notice dismissal, theme
// application, and settings/history event subscription cleanup.

import '@testing-library/jest-dom/vitest';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { App } from '../../../src/renderer/App';
import { useUiStore } from '../../../src/renderer/stores/uiStore';
import { resetRendererState } from './helpers/setup';
import type { MockApi } from './helpers/mockApi';
import { appSettings, appStatus, historyList, secretStatus } from './helpers/fixtures';

let api: MockApi;

beforeEach(() => {
  api = resetRendererState();
  api.app.status.mockResolvedValue({ ok: true, data: appStatus() });
  api.settings.get.mockResolvedValue({ ok: true, data: appSettings() });
  api.secrets.status.mockResolvedValue({ ok: true, data: secretStatus() });
  api.history.list.mockResolvedValue({ ok: true, data: historyList([]) });
});

afterEach(() => {
  cleanup();
  document.documentElement.removeAttribute('data-theme');
});

describe('App', () => {
  it('shows the status header and the search view first', async () => {
    render(<App />);

    expect(await screen.findByText(/v0\.1\.0/)).toBeInTheDocument();
    expect(screen.getByLabelText('Search view')).not.toHaveAttribute('hidden');
    expect(screen.getByLabelText('Summary view')).toHaveAttribute('hidden');
    expect(screen.getByRole('navigation', { name: 'Application views' })).toBeInTheDocument();
  });

  it('navigates between views with aria-current feedback', () => {
    render(<App />);

    const summaryButton = screen.getByRole('button', { name: 'Summary' });
    expect(summaryButton).not.toHaveAttribute('aria-current');
    fireEvent.click(summaryButton);

    expect(screen.getByLabelText('Summary view')).not.toHaveAttribute('hidden');
    expect(screen.getByLabelText('Search view')).toHaveAttribute('hidden');
    expect(screen.getByRole('button', { name: 'Summary' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('button', { name: 'Search' })).not.toHaveAttribute('aria-current');
  });

  it('applies the configured theme without inline styles', async () => {
    api.settings.get.mockResolvedValue({ ok: true, data: appSettings({ theme: 'dark' }) });
    render(<App />);

    await waitFor(() =>
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark'),
    );

    const emitSettings = api.events.onSettingsChanged.mock.calls[0][0];
    act(() => {
      emitSettings(appSettings({ theme: 'light' }));
    });
    expect(document.documentElement.getAttribute('data-theme')).toBe('light');

    act(() => {
      emitSettings(appSettings({ theme: 'system' }));
    });
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false);
  });

  it('refreshes history silently when the history-changed event fires', async () => {
    render(<App />);
    await waitFor(() => expect(api.history.list).toHaveBeenCalledTimes(1));

    const emitHistory = api.events.onHistoryChanged.mock.calls[0][0];
    act(() => {
      emitHistory({ reason: 'saved' });
    });

    await waitFor(() => expect(api.history.list).toHaveBeenCalledTimes(2));
  });

  it('unsubscribes from every bridge event on unmount', () => {
    const { unmount } = render(<App />);

    const progressUnsubscribes = api.events.onProgress.mock.results.map((result) => result.value);
    const settingsUnsubscribe = api.events.onSettingsChanged.mock.results[0].value;
    const historyUnsubscribe = api.events.onHistoryChanged.mock.results[0].value;
    // One subscription per mounted view plus none called yet.
    expect(progressUnsubscribes.length).toBeGreaterThan(0);
    for (const unsubscribe of progressUnsubscribes) {
      expect(unsubscribe).toHaveBeenCalledTimes(0);
    }

    unmount();

    for (const unsubscribe of progressUnsubscribes) {
      expect(unsubscribe).toHaveBeenCalledTimes(1);
    }
    expect(settingsUnsubscribe).toHaveBeenCalledTimes(1);
    expect(historyUnsubscribe).toHaveBeenCalledTimes(1);
  });

  it('renders and dismisses a global notice', () => {
    act(() => {
      useUiStore.getState().setNotice('Search saved to local history.');
    });
    render(<App />);

    expect(screen.getByText('Search saved to local history.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(screen.queryByText('Search saved to local history.')).not.toBeInTheDocument();
  });
});
