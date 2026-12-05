/**
 * Rendering stress only: the WebSocket is replaced by one that sends invented vehicles, because
 * real runs on synchro_town do not reliably reach 400. Never mistaken for simulation results.
 */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import * as lib from './shots-lib.mjs';

const geometry = JSON.parse(
  readFileSync(
    resolve(import.meta.dirname, '../../sumo/networks/synchro_town/geometry.json'),
    'utf-8',
  ),
);
const lanes = geometry.lanes.filter((l) => l.allow.includes('passenger'));
const TYPES = ['car', 'motorcycle', 'car', 'rickshaw', 'wagon', 'motorcycle', 'bus', 'truck'];

function snapshot(t, count) {
  const vehicles = Array.from({ length: count }, (_, i) => {
    const shape = lanes[i % lanes.length].shape;
    const [a, b] = [shape[0], shape[shape.length - 1]];
    const part = (i * 0.137 + t * 0.012) % 1;
    const angle = (Math.atan2(b[0] - a[0], b[1] - a[1]) * 180) / Math.PI;
    const x = a[0] + (b[0] - a[0]) * part;
    const y = a[1] + (b[1] - a[1]) * part;
    return [`s${i}`, x, y, (angle + 360) % 360, TYPES[i % TYPES.length], 8, i % 7 === 0];
  });
  const kpis = { avg_wait: 0, queued: 0, throughput_vph: 0, vehicles: count };
  return { type: 'snapshot', t, vehicles, signals: {}, queues: {}, kpis };
}

export async function synthetic(web, runId) {
  const results = [];
  for (const [count, uncapped] of [
    [400, false],
    [600, false],
    [400, true],
  ]) {
    const { browser, page } = await lib.openBrowser(web, { uncapped });
    let timer;
    await page.routeWebSocket(/\/ws\/runs\//, (socket) => {
      let t = 1;
      const status = { type: 'status', run_id: runId, status: 'RUNNING', speed: '1x' };
      socket.send(JSON.stringify({ ...status, paused: false, t: 0 }));
      timer = setInterval(() => socket.send(JSON.stringify(snapshot(t++, count))), 100);
      socket.onClose(() => clearInterval(timer));
    });
    await lib.open3d(page, web, runId);
    for (const quality of ['high', 'low']) {
      await page.getByLabel('Quality').selectOption(quality);
      await lib.sleep(2500);
      await lib.preset(page, 'Overview');
      const result = await lib.measure(page, 5);
      results.push({ vehicles: count, limit: uncapped ? 'none' : '60 Hz', quality, ...result });
    }
    clearInterval(timer);
    await browser.close();
  }
  return results;
}
