import { test, expect } from 'playwright/test';
import fs from 'node:fs';
import {
  callsFor,
  cleanupProfile,
  createProfile,
  installFakeTools,
  launchApp,
  navTo,
  view,
  writeSettings,
} from './helpers';

// Optional: set DB_PICKER_SHOTS to a folder to keep screenshots of the open list.
const SHOTS = process.env.DB_PICKER_SHOTS;

for (const theme of ['light', 'dark'] as const) {
  test(`DBPICK-01 (${theme}): the list opens by mouse with every database although the field says pubmed, and a chosen database reaches the request`, async () => {
    const profile = createProfile();
    installFakeTools(profile);
    writeSettings(profile, { binaryDirectory: profile.binDir, theme });
    const session = await launchApp(profile);
    try {
      const { page } = session;
      await navTo(page, 'Search');
      const searchView = view(page, 'Search view');
      const field = searchView.getByRole('combobox', { name: 'Database' });
      await expect(field).toHaveValue('pubmed');

      // Keyboard focus alone does not open it.
      await field.focus();
      await expect(field).toHaveAttribute('aria-expanded', 'false');

      await field.click();
      const list = searchView.getByRole('listbox');
      await expect(list).toBeVisible();
      expect(await list.getByRole('option').count()).toBeGreaterThan(30);
      await expect(list.getByRole('option', { name: /^pubmed PubMed/ })).toHaveAttribute('aria-selected', 'true');

      // The popup is readable and inside the window, in this theme.
      await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
      const popup = searchView.locator('.db-combo-popup');
      const box = await popup.boundingBox();
      const size = await page.evaluate(() => ({ width: window.innerWidth, height: window.innerHeight }));
      expect(box).not.toBeNull();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.y).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(size.width);
      expect(box!.y + box!.height).toBeLessThanOrEqual(size.height);
      const colors = await popup.evaluate((element) => {
        const style = getComputedStyle(element);
        return { background: style.backgroundColor, text: getComputedStyle(element.querySelector('.db-combo-name')!).color };
      });
      expect(colors.background).not.toBe(colors.text);
      if (SHOTS) {
        fs.mkdirSync(SHOTS, { recursive: true });
        await page.screenshot({ path: `${SHOTS}/database-list-${theme}.png` });
      }

      await list.getByRole('option', { name: /^gene Gene/ }).click();
      await expect(field).toHaveValue('gene');
      await expect(list).toBeHidden();

      await searchView.locator('#search-term').fill('brca1');
      await searchView.getByRole('button', { name: 'Run search' }).click();
      await expect(searchView.locator('section[aria-label="Search result"]')).toBeVisible();
      const calls = callsFor(profile, 'nquire').map((call) => call.args.join(' '));
      expect(calls.length).toBeGreaterThan(0);
      expect(calls[0]).toMatch(/\bgene\b/);
      expect(calls[0]).not.toMatch(/pubmed/);
    } finally {
      await session.close();
      cleanupProfile(profile);
    }
  });
}
