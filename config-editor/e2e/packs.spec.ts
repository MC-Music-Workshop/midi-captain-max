import { test, expect, type Page } from '@playwright/test';
import { loadApp, oneButtonConfig } from './helpers';

// Install Pack… sets the selected pedal up from a .mcmpack file.
async function loadWithPack(page: Page, devices: string[], confirm = true) {
  await page.addInitScript(({ devices, confirm }) => {
    (window as any).__E2E_OPEN_PATH__ = '/e2e/visibox.mcmpack';
    (window as any).__E2E_PACK__ = { name: 'Visibox', devices };
    (window as any).__E2E_ASK__ = confirm;
  }, { devices, confirm });
  await loadApp(page, oneButtonConfig());
  await page.getByRole('button', { name: 'Install Pack…' }).click();
}

const dialog = (page: Page) => page.evaluate(() => (window as any).__E2E_DIALOG__);
const installed = (page: Page) => page.evaluate(() => (window as any).__E2E_PACK_INSTALL__);

test('installs the pack on the connected pedal and restarts it', async ({ page }) => {
  await loadWithPack(page, ['one1']);

  await expect(page.locator('footer .status')).toContainText('Visibox installed. Device restarting');
  expect(await installed(page)).toEqual({
    path: '/e2e/visibox.mcmpack', devicePath: '/e2e/MIDICAPTAIN', device: 'one1',
  });
});

test('writes nothing when the user cancels', async ({ page }) => {
  await loadWithPack(page, ['one1'], false);
  await expect.poll(() => dialog(page)).toContain('Install Visibox on this');
  expect(await installed(page)).toBeUndefined();
});

test('writes nothing when the pack has no layout for this model', async ({ page }) => {
  await loadWithPack(page, ['std10']);
  await expect.poll(() => dialog(page)).toContain('Visibox has no layout for');
  expect(await installed(page)).toBeUndefined();
});
