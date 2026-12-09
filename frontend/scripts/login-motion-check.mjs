/** Login page: with reduced motion the picture never changes; without it, it does. */
import { chromium } from 'playwright-core';
const WEB = process.argv[2] ?? 'http://localhost:5173';
const browser = await chromium.launch({
  channel: 'msedge',
  headless: true,
  args: ['--enable-gpu', '--ignore-gpu-blocklist', '--use-angle=d3d11'],
});
for (const reduce of [true, false]) {
  const page = await (
    await browser.newContext({
      viewport: { width: 1280, height: 800 },
      reducedMotion: reduce ? 'reduce' : 'no-preference',
    })
  ).newPage();
  await page.goto(`${WEB}/login`);
  await page.locator('canvas').first().waitFor({ timeout: 60000 });
  await new Promise((r) => setTimeout(r, 4000));
  const a = await page.screenshot();
  await new Promise((r) => setTimeout(r, 3000));
  const b = await page.screenshot();
  console.log(
    reduce ? 'reduced motion: ' : 'normal motion:  ',
    a.equals(b) ? 'identical after 3 s (stopped)' : 'changed after 3 s (moving)',
  );
}
await browser.close();
