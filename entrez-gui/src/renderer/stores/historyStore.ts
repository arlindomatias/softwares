// src/renderer/stores/historyStore.ts
// Shared history entry list (NCBI sessions + local snapshots). Loaded and
// refreshed through the typed preload API; mutations here are optimistic
// local mirrors that the authoritative history:changed refresh reconciles.

import { create } from 'zustand';
import type { HistoryEntry, HistoryListResult, NormalizedError } from '../../shared';
import { envelope } from '../lib/request';

interface HistoryState {
  entries: HistoryEntry[];
  loading: boolean;
  error: NormalizedError | null;
  refresh: (options?: { silent?: boolean }) => Promise<void>;
  setEntries: (entries: HistoryEntry[]) => void;
  removeEntry: (historyId: string) => void;
  clearLocalEntries: () => void;
  reset: () => void;
}

async function fetchList(): Promise<{ ok: true; data: HistoryListResult } | { ok: false; error: NormalizedError }> {
  const res = await window.entrezGui.history.list(envelope({}));
  return res;
}

export const useHistoryStore = create<HistoryState>((set) => ({
  entries: [],
  loading: false,
  error: null,
  refresh: async (options) => {
    const silent = options?.silent === true;
    if (!silent) set({ loading: true, error: null });
    try {
      const res = await fetchList();
      if (res.ok) set({ entries: res.data.entries, loading: false });
      else set({ error: res.error, loading: false });
    } catch {
      set({ loading: false });
    }
  },
  setEntries: (entries) => set({ entries }),
  removeEntry: (historyId) => set((state) => ({ entries: state.entries.filter((e) => e.id !== historyId) })),
  clearLocalEntries: () => set((state) => ({ entries: state.entries.filter((e) => e.kind !== 'local') })),
  reset: () => set({ entries: [], loading: false, error: null }),
}));
