// src/renderer/hooks/useIdsOrHistoryForm.ts
// Shared "explicit IDs or NCBI history session" input state used by the
// Summary, Fetch, and Links views. Drafts only apply when the store's active
// view matches the requesting view, so every mounted view can safely watch
// for drafts without stealing them.

import { useCallback, useEffect, useMemo, useState } from 'react';
import type { ViewId } from '../stores/uiStore';
import { useUiStore } from '../stores/uiStore';
import { useHistoryStore } from '../stores/historyStore';
import { checkIdsText, parseIds } from '../lib/validation';

export type InputMode = 'ids' | 'history';

export interface SessionOption {
  id: string;
  label: string;
  webEnv: string;
  queryKey: number;
}

export interface ResolvedSource {
  ids?: string[];
  webEnv?: string;
  queryKey?: number;
}

interface IncomingSession {
  webEnv: string;
  queryKey: number;
  label: string;
}

export interface IdsOrHistoryForm {
  mode: InputMode;
  setMode: (mode: InputMode) => void;
  idsText: string;
  setIdsText: (value: string) => void;
  markIdsTouched: () => void;
  idsTouched: boolean;
  idsError: string | null;
  historyId: string;
  setHistoryId: (value: string) => void;
  markHistoryTouched: () => void;
  historyTouched: boolean;
  historyError: string | null;
  sessionOptions: SessionOption[];
  sourceValid: boolean;
  resolve: () => ResolvedSource | null;
}

function findSession(
  historyId: string,
  incoming: IncomingSession | null,
  options: SessionOption[],
): SessionOption | null {
  if (historyId === '__incoming__') {
    return incoming
      ? { id: '__incoming__', label: incoming.label, webEnv: incoming.webEnv, queryKey: incoming.queryKey }
      : null;
  }
  return options.find((option) => option.id === historyId) ?? null;
}

export function useIdsOrHistoryForm(view: ViewId): IdsOrHistoryForm {
  const draft = useUiStore((s) => s.draft);
  const activeView = useUiStore((s) => s.activeView);
  const consumeDraft = useUiStore((s) => s.consumeDraft);
  const entries = useHistoryStore((s) => s.entries);

  const [mode, setMode] = useState<InputMode>('ids');
  const [idsText, setIdsText] = useState('');
  const [idsTouched, setIdsTouched] = useState(false);
  const [historyId, setHistoryId] = useState('');
  const [historyTouched, setHistoryTouched] = useState(false);
  const [incoming, setIncoming] = useState<IncomingSession | null>(null);

  // Apply an incoming draft, but only in the view it was targeted at.
  useEffect(() => {
    if (!draft || activeView !== view) return;
    if (draft.ids && draft.ids.length > 0) {
      setMode('ids');
      setIdsText(draft.ids.join('\n'));
      setIdsTouched(false);
    } else if (draft.webEnv && typeof draft.queryKey === 'number') {
      setMode('history');
      setIncoming({
        webEnv: draft.webEnv,
        queryKey: draft.queryKey,
        label: draft.label ?? 'Incoming session',
      });
      setHistoryId('__incoming__');
      setHistoryTouched(false);
    }
    consumeDraft();
  }, [draft, activeView, view, consumeDraft]);

  const sessionOptions = useMemo(() => {
    const options: SessionOption[] = [];
    if (incoming) {
      options.push({
        id: '__incoming__',
        label: `${incoming.label} (query key ${incoming.queryKey})`,
        webEnv: incoming.webEnv,
        queryKey: incoming.queryKey,
      });
    }
    for (const entry of entries) {
      if (entry.kind !== 'ncbi') continue;
      options.push({
        id: entry.id,
        label: `${entry.label} — ${entry.db} (${entry.count} results, query key ${entry.queryKey})`,
        webEnv: entry.webEnv,
        queryKey: entry.queryKey,
      });
    }
    return options;
  }, [entries, incoming]);

  const idsError = useMemo(() => {
    if (mode !== 'ids') return null;
    const check = checkIdsText(idsText);
    return check.ok ? null : (check.message ?? 'Invalid IDs.');
  }, [mode, idsText]);

  const historyError = useMemo(() => {
    if (mode !== 'history') return null;
    return findSession(historyId, incoming, sessionOptions) ? null : 'Choose an NCBI history session.';
  }, [mode, historyId, incoming, sessionOptions]);

  const sourceValid = mode === 'ids' ? idsError === null : historyError === null;

  const resolve = useCallback((): ResolvedSource | null => {
    if (mode === 'ids') {
      if (checkIdsText(idsText).ok) {
        const { ids } = parseIds(idsText);
        if (ids.length > 0) return { ids };
      }
      return null;
    }
    const session = findSession(historyId, incoming, sessionOptions);
    return session ? { webEnv: session.webEnv, queryKey: session.queryKey } : null;
  }, [mode, idsText, historyId, incoming, sessionOptions]);

  return {
    mode,
    setMode,
    idsText,
    setIdsText,
    markIdsTouched: () => setIdsTouched(true),
    idsTouched,
    idsError,
    historyId,
    setHistoryId,
    markHistoryTouched: () => setHistoryTouched(true),
    historyTouched,
    historyError,
    sessionOptions,
    sourceValid,
    resolve,
  };
}
