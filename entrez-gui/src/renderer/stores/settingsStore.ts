// src/renderer/stores/settingsStore.ts
// Shared settings/secrets-status state loaded from the preload bridge.
// Secret values themselves never enter this store; only SecretStatus flags.

import { create } from 'zustand';
import type { AppSettings, SecretStatus } from '../../shared/app';
import type { NormalizedError } from '../../shared/errors';
import { envelope } from '../lib/request';

interface SettingsState {
  settings: AppSettings | null;
  secretStatus: SecretStatus | null;
  loading: boolean;
  error: NormalizedError | null;
  load: () => Promise<void>;
  applySettings: (settings: AppSettings) => void;
  applySecretStatus: (status: SecretStatus) => void;
  reset: () => void;
}

export const useSettingsStore = create<SettingsState>((set, get) => ({
  settings: null,
  secretStatus: null,
  loading: false,
  error: null,
  load: async () => {
    if (get().loading) return;
    set({ loading: true, error: null });
    try {
      const res = await window.entrezGui.settings.get(envelope({}));
      if (res.ok) set({ settings: res.data, loading: false });
      else set({ error: res.error, loading: false });
    } catch {
      set({ loading: false, error: null });
    }
  },
  applySettings: (settings) => set({ settings }),
  applySecretStatus: (secretStatus) => set({ secretStatus }),
  reset: () => set({ settings: null, secretStatus: null, loading: false, error: null }),
}));
