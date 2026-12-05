/**
 * `npm run shots`: load the 3D view against the REAL backend in a headless browser, save PNGs of
 * the camera presets and scenes to docs/screenshots/3d/, measure frame rates and check that
 * leaving the view frees its GPU resources.
 *
 * Needs the API running (SYNCHRO_API, default http://localhost:8000) and Microsoft Edge
 * (SHOTS_BROWSER=chrome for Chrome). It creates one scenario and its runs in that database.
 */
import { mkdirSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { createServer } from 'vite';

import * as lib from './shots-lib.mjs';
import { synthetic } from './shots-stress.mjs';

const { sleep } = lib;
const ROOT = resolve(import.meta.dirname, '..');
const OUT = resolve(ROOT, '../docs/screenshots/3d');
const API = process.env.SYNCHRO_API ?? 'http://localhost:8000';
const PORT = 5198;
const WEB = `http://localhost:${PORT}`;
const TOWN = 'synchro_town';

async function shot(page, name) {
  await lib.view(page).screenshot({ path: resolve(OUT, `${name}.png`) });
  console.log(`  saved docs/screenshots/3d/${name}.png`);
}

async function waitFor(what, test, seconds = 120) {
  for (let i = 0; i < seconds * 2; i += 1) {
    if (await test()) return;
    await sleep(500);
  }
  throw new Error(`timed out waiting for ${what}`);
}

async function scenes(page, api, run) {
  const patch = (body) => api('PATCH', `/runs/${run}`, body);
  const simTime = async () => (await api('GET', `/runs/${run}`)).sim_time_sec;
  await lib.open3d(page, WEB, run);

  console.log('idle junction (first seconds of the run)');
  await lib.junction(page, 'Bazaar Chowk');
  await patch({ paused: true });
  await shot(page, '01-idle-junction');
  await patch({ paused: false, speed: 'max' });
  await waitFor('simulated 5 minutes', async () => (await simTime()) >= 300);
  await patch({ speed: '1x' });
  await sleep(3000);

  console.log('rush hour, one picture per preset');
  await lib.preset(page, 'Overview');
  await patch({ paused: true });
  await sleep(500);
  await shot(page, '02-rush-hour-overview');
  await lib.preset(page, 'Street level');
  await shot(page, '03-preset-street');
  await lib.junction(page, 'School Chowk');
  await shot(page, '04-preset-junction-school-chowk');
  await patch({ paused: false });

  console.log('lane closure with cones');
  await api('POST', `/runs/${run}/incidents`, {
    type: 'LANE_CLOSURE',
    target_edge_id: 'eb_p2_j2',
    lane_index: 1,
    duration_sec: 600,
  });
  await lib
    .view(page)
    .getByText(/Lane closure on eb_p2_j2/)
    .waitFor({ timeout: 30_000 });
  await sleep(6000); // let traffic react
  await patch({ paused: true });
  await lib.junction(page, 'School Chowk');
  await shot(page, '05-lane-closure-cones');
  await patch({ paused: false, speed: '3x' });

  console.log('ambulance pre-emption');
  await api('POST', `/runs/${run}/incidents`, {
    type: 'EMERGENCY_VEHICLE',
    target_edge_id: 'eb_p3_j3',
    duration_sec: 300,
  });
  const held = page.getByText(/Signals pre-empted for the ambulance/);
  await held.waitFor({ timeout: 60_000 });
  await patch({ speed: '1x' });
  await lib.preset(page, 'Follow ambulance');
  await sleep(1500);
  await shot(page, '06-preset-follow-ambulance');
  await held.waitFor({ timeout: 60_000 });
  await patch({ paused: true });
  const where = (await held.innerText()).split(': ')[1]?.split(', ')[0] ?? 'Bazaar Chowk';
  await lib.junction(page, where);
  await shot(page, '07-ambulance-preemption');
  await patch({ paused: false });
}

/** Frame rates with the real run still moving at 1x. */
async function frames(page, run) {
  const results = [];
  await lib.open3d(page, WEB, run);
  for (const quality of ['high', 'low']) {
    await page.getByLabel('Quality').selectOption(quality);
    await sleep(3000);
    for (const [name, go] of [
      ['overview', () => lib.preset(page, 'Overview')],
      ['junction', () => lib.junction(page, 'School Chowk')],
    ]) {
      await go();
      const result = await lib.measure(page);
      results.push({ quality, camera: name, vehicles: await lib.vehicleCount(page), ...result });
    }
  }
  await page.getByLabel('Quality').selectOption('high');
  return results;
}

/** Switch 2D/3D a few times: nothing may stay behind. */
async function leaks(page, run) {
  await lib.open3d(page, WEB, run);
  const rounds = [];
  for (let i = 0; i < 5; i += 1) {
    const inside = await page.evaluate(() => ({
      resources: window.__synchro3d.resources(),
      geometries: window.__synchro3d.memory().geometries,
      textures: window.__synchro3d.memory().textures,
    }));
    await page.getByRole('button', { name: '2D', exact: true }).click();
    await sleep(900);
    const after = await page.evaluate(() => window.__synchro3d.resources());
    rounds.push({ ...inside, resourcesAfterLeaving: after });
    await page.getByRole('button', { name: '3D', exact: true }).click();
    await lib.view(page).locator('canvas').waitFor();
    await sleep(2000);
  }
  return rounds;
}

async function main() {
  mkdirSync(OUT, { recursive: true });
  process.env.SYNCHRO_API = API; // read by vite.config.ts for its proxy
  const server = await createServer({ root: ROOT, server: { port: PORT, strictPort: true } });
  await server.listen();
  const api = await lib.connectApi(API);
  const town = (await api('GET', '/networks')).items.find((n) => n.name === TOWN);
  const scenario = await api('POST', '/scenarios', {
    name: `3D shots ${new Date().toISOString()}`,
    network_id: town.id,
    demand_type: 'RUSH_HOUR',
    duration_sec: 3600,
    random_seed: 2026,
  });
  const runs = [];
  const start = async () => {
    const body = { scenario_id: scenario.id, mode: 'ADAPTIVE', speed: '1x' };
    const { run_id: id } = await api('POST', '/runs', body);
    runs.push(id);
    return id;
  };
  const report = { date: new Date().toISOString() };
  const problems = new Set();
  try {
    const run = await start();
    const normal = await lib.openBrowser(WEB);
    report.renderer = await lib.rendererName(normal.page);
    console.log('renderer:', report.renderer);
    if (/swiftshader|software|basic render/i.test(report.renderer)) {
      console.log('WARNING: software rendering; frame rates below do not describe a real GPU');
    }
    await scenes(normal.page, api, run);
    console.log('frame rates, 60 Hz limit');
    report.capped = await frames(normal.page, run);
    console.table(report.capped);
    console.log('switching 2D and 3D');
    report.leaks = await leaks(normal.page, run);
    console.table(report.leaks);
    for (const p of normal.problems) problems.add(p);
    await normal.browser.close();

    console.log('frame rates, limit removed (shows the cost of High against Low)');
    const free = await lib.openBrowser(WEB, { uncapped: true });
    report.uncapped = await frames(free.page, run);
    console.table(report.uncapped);
    await free.browser.close();

    console.log('SYNTHETIC stress (made-up vehicles, real renderer)');
    report.synthetic = await synthetic(WEB, run);
    console.table(report.synthetic);
  } finally {
    for (const id of runs) await api('DELETE', `/runs/${id}`).catch(() => undefined);
    await server.close();
  }
  report.consoleProblems = [...problems];
  console.log('console problems:', report.consoleProblems);
  writeFileSync(resolve(OUT, 'measurements.json'), `${JSON.stringify(report, null, 2)}\n`);
  console.log('saved docs/screenshots/3d/measurements.json');
}

await main();
