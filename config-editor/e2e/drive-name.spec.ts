import { test, expect } from '@playwright/test';
import { loadApp, oneButtonConfig, readStoreJson } from './helpers';

// The way out of an unwanted drive rename (#41): with a pedal connected, Device
// Settings says what USB Drive Name will rename its drive to at the next
// start-up, and Keep puts the drive's current name back in the field. The
// mocked pedal's drive is called MIDICAPTAIN (helpers.ts scan_devices).

test('a name that would rename the drive shows the notice; Keep restores the current name', async ({ page }) => {
  await loadApp(page, { ...oneButtonConfig(), usb_drive_name: 'STAGE_L' });

  const notice = page.getByRole('status').filter({ hasText: 'next time the pedal starts up' });
  await expect(notice).toContainText('MIDICAPTAIN');
  await expect(notice).toContainText('STAGE_L');
  await notice.screenshot({ path: 'test-results/drive-name-notice.png' });

  await notice.getByRole('button', { name: 'Keep MIDICAPTAIN' }).click();

  await expect(page.locator('#usb-drive-name')).toHaveValue('MIDICAPTAIN');
  await expect(notice).toHaveCount(0);
  expect((await readStoreJson(page)).usb_drive_name).toBe('MIDICAPTAIN');
});

test('no notice when the field is blank or already matches the drive', async ({ page }) => {
  await loadApp(page, oneButtonConfig());
  await expect(page.locator('#usb-drive-name')).toBeVisible();
  await expect(page.getByText('next time the pedal starts up')).toHaveCount(0);

  await loadApp(page, { ...oneButtonConfig(), usb_drive_name: 'MIDICAPTAIN' });
  await expect(page.locator('#usb-drive-name')).toHaveValue('MIDICAPTAIN');
  await expect(page.getByText('next time the pedal starts up')).toHaveCount(0);
});
