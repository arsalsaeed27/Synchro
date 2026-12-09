/**
 * Opens the live 3D view at 08:00 and 17:00 against the real API, saves a screenshot of each to
 * docs/screenshots/3d/ and lists everything the map-only view shows (text, buttons, hover cards).
 * Run: SYNCHRO_API=http://localhost:8000 node scripts/map-only-check.mjs <web url>
 */
import { resolve } from 'node:path';

import * as lib from './shots-lib.mjs';

const API = process.env.SYNCHRO_API ?? 'http://localhost:8000';
const WEB = process.argv[2] ?? 'http://localhost:5173';
const OUT = resolve(import.meta.dirname, '../../docs/screenshots/3d');
const api = await lib.connectApi(API);
const town = (await api('GET', '/networks')).items.find((n) => n.name === 'synchro_town');
const { browser, page, problems } = await lib.openBrowser(WEB);
const report = [];
for (const clock of ['08:00', '17:00']) {
  const scenario = await api('POST', '/scenarios', {
    name: `Map check ${clock} ${Date.now()}`,
    network_id: town.id,
    demand_type: 'RUSH_HOUR',
    duration_sec: 3600,
    random_seed: 2026,
    start_time: clock,
  });
  const { run_id: run } = await api('POST', '/runs', {
    scenario_id: scenario.id,
    mode: 'ADAPTIVE',
    speed: 'max',
  });
  await lib.open3d(page, WEB, run);
  for (let i = 0; i < 120; i += 1) {
    if ((await api('GET', `/runs/${run}`)).sim_time_sec >= 240) break;
    await lib.sleep(500);
  }
  await api('PATCH', `/runs/${run}`, { speed: '1x' });
  await lib.sleep(2500);
  await lib.preset(page, 'Overview');
  const v = lib.view(page);
  await page.mouse.move(800, 500); // hover over the map
  await lib.sleep(600);
  await v.screenshot({ path: resolve(OUT, `map-only-${clock.replace(':', '')}.png`) });
  const info = await v.evaluate((el) => ({
    text: el.innerText.replace(/\s+/g, ' ').trim(),
    buttons: [...el.querySelectorAll('button')].map((b) => ({
      label: b.getAttribute('aria-label'),
      text: b.innerText.trim(),
    })),
    inputs: el.querySelectorAll('input,select').length,
  }));
  report.push({ clock, run, ...info });
  await api('PATCH', `/runs/${run}`, { paused: true }).catch(() => {});
  await api('POST', `/runs/${run}/stop`).catch(() => {});
}
console.log(JSON.stringify(report, null, 1));
console.log('console problems:', [...problems]);
await browser.close();
