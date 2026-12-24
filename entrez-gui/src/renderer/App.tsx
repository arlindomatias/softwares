// src/renderer/App.tsx
// Application shell: header with app status, view navigation, global notice
// region, and all seven views mounted (inactive views are hidden so form
// state survives navigation). Subscribes to settings/history change events
// and tears every subscription down on unmount.

import { useEffect, useState } from 'react';
import type { AppStatus } from '../shared/app';
import { envelope } from './lib/request';
import { useUiStore, type ViewId } from './stores/uiStore';
import { useSettingsStore } from './stores/settingsStore';
import { useHistoryStore } from './stores/historyStore';
import { SearchView } from './views/SearchView';
import { SummaryView } from './views/SummaryView';
import { FetchView } from './views/FetchView';
import { LinksView } from './views/LinksView';
import { HistoryView } from './views/HistoryView';
import { FreeCommandView } from './views/FreeCommandView';
import { SettingsView } from './views/SettingsView';

const NAV: ReadonlyArray<{ id: ViewId; label: string }> = [
  { id: 'search', label: 'Search' },
  { id: 'summary', label: 'Summary' },
  { id: 'fetch', label: 'Fetch' },
  { id: 'links', label: 'Links' },
  { id: 'history', label: 'History' },
  { id: 'free', label: 'Free Command' },
  { id: 'settings', label: 'Settings' },
];

export function App(): JSX.Element {
  const activeView = useUiStore((s) => s.activeView);
  const navigate = useUiStore((s) => s.navigate);
  const notice = useUiStore((s) => s.notice);
  const setNotice = useUiStore((s) => s.setNotice);
  const settings = useSettingsStore((s) => s.settings);
  const applySettings = useSettingsStore((s) => s.applySettings);
  const refreshHistory = useHistoryStore((s) => s.refresh);

  const [status, setStatus] = useState<AppStatus | null>(null);

  useEffect(() => {
    let mounted = true;
    void window.entrezGui.app.status(envelope({})).then(
      (res) => {
        if (mounted && res.ok) setStatus(res.data);
      },
      () => {
        // App status is optional metadata; the header stays minimal.
      },
    );
    const unsubscribeSettings = window.entrezGui.events.onSettingsChanged((next) => applySettings(next));
    const unsubscribeHistory = window.entrezGui.events.onHistoryChanged(() => {
      void refreshHistory({ silent: true });
    });
    return () => {
      mounted = false;
      unsubscribeSettings();
      unsubscribeHistory();
    };
  }, [applySettings, refreshHistory]);

  // Apply the configured theme without inline styles (CSP forbids them).
  useEffect(() => {
    if (!settings) return;
    if (settings.theme === 'system') document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', settings.theme);
  }, [settings]);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <header className="app-header">
        <div className="app-brand">
          <h1 className="app-title">entrez-gui</h1>
          {status && (
            <span className="app-meta">
              v{status.appVersion} · {status.platform} · API v{status.apiVersion}
            </span>
          )}
        </div>
        {notice && (
          <div className="notice" role="status">
            <span>{notice}</span>
            <button type="button" className="btn btn-quiet" onClick={() => setNotice(null)}>
              Dismiss
            </button>
          </div>
        )}
      </header>

      <nav className="app-nav" aria-label="Application views">
        {NAV.map((item) => (
          <button
            key={item.id}
            type="button"
            className={`nav-btn${activeView === item.id ? ' nav-btn-active' : ''}`}
            aria-current={activeView === item.id ? 'page' : undefined}
            onClick={() => navigate(item.id)}
          >
            {item.label}
          </button>
        ))}
      </nav>

      <main id="main-content" className="app-main" tabIndex={-1}>
        <section className="view" hidden={activeView !== 'search'} aria-label="Search view">
          <SearchView />
        </section>
        <section className="view" hidden={activeView !== 'summary'} aria-label="Summary view">
          <SummaryView />
        </section>
        <section className="view" hidden={activeView !== 'fetch'} aria-label="Fetch view">
          <FetchView />
        </section>
        <section className="view" hidden={activeView !== 'links'} aria-label="Links view">
          <LinksView />
        </section>
        <section className="view" hidden={activeView !== 'history'} aria-label="History view">
          <HistoryView />
        </section>
        <section className="view" hidden={activeView !== 'free'} aria-label="Free Command view">
          <FreeCommandView />
        </section>
        <section className="view" hidden={activeView !== 'settings'} aria-label="Settings view">
          <SettingsView />
        </section>
      </main>

      <footer className="app-footer">
        <span>
          Desktop client for NCBI Entrez Direct · commands run locally without a shell · no telemetry
        </span>
      </footer>
    </div>
  );
}
