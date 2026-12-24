import { test, expect } from 'playwright/test';
import { cleanupProfile, createProfile, installFakeTools, launchApp } from './helpers';

test('smoke: launches built app with isolated profile', async () => {
  const profile = createProfile();
  installFakeTools(profile);
  const session = await launchApp(profile);
  try {
    await expect(session.page.locator('.app-title')).toHaveText('entrez-gui');
    const url = session.page.url();
    expect(url.startsWith('app://entrez-gui/')).toBe(true);
  } finally {
    await session.close();
    cleanupProfile(profile);
  }
});
