// src/renderer/stores/uiStore.ts
// Tiny cross-view UI state: active navigation target, an optional draft
// handed to the target view, and a dismissible global notice.

import { create } from 'zustand';
import type { SafeValue } from '../../shared/errors';

export type ViewId = 'search' | 'summary' | 'fetch' | 'links' | 'history' | 'free' | 'settings';

/** Prefill data passed to a view when navigating (replay/follow-up actions). */
export interface ViewDraft {
  ids?: string[];
  webEnv?: string;
  queryKey?: number;
  db?: string;
  label?: string;
  params?: Record<string, SafeValue>;
}

interface UiState {
  activeView: ViewId;
  draft: ViewDraft | null;
  notice: string | null;
  navigate: (view: ViewId, draft?: ViewDraft) => void;
  consumeDraft: () => void;
  setNotice: (notice: string | null) => void;
  reset: () => void;
}

const initialState = {
  activeView: 'search' as ViewId,
  draft: null as ViewDraft | null,
  notice: null as string | null,
};

export const useUiStore = create<UiState>((set) => ({
  ...initialState,
  navigate: (view, draft) => set({ activeView: view, draft: draft ?? null }),
  consumeDraft: () => set({ draft: null }),
  setNotice: (notice) => set({ notice }),
  reset: () => set({ ...initialState }),
}));
