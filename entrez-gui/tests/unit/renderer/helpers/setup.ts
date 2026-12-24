// tests/unit/renderer/helpers/setup.ts
// Shared beforeEach/afterEach wiring for renderer component tests: fresh
// mock bridge, reset module-level stores, and RTL cleanup.

import { fireEvent } from '@testing-library/react';
import { installMockApi, type MockApi } from './mockApi';
import { useUiStore } from '../../../../src/renderer/stores/uiStore';
import { useSettingsStore } from '../../../../src/renderer/stores/settingsStore';
import { useHistoryStore } from '../../../../src/renderer/stores/historyStore';

/** Resets every renderer store and installs a fresh mock bridge. */
export function resetRendererState(): MockApi {
  useUiStore.getState().reset();
  useSettingsStore.getState().reset();
  useHistoryStore.getState().reset();
  return installMockApi();
}

/**
 * Submits the form that contains the given button. jsdom form submission via
 * button click is version-dependent, so tests dispatch submit explicitly.
 */
export function submitFrom(button: HTMLElement): void {
  const form = button.closest('form');
  if (!form) throw new Error('Expected the button to live inside a form.');
  fireEvent.submit(form);
}
