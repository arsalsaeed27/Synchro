/** Helpers of `npm run shots`: the real API, a headless browser and frame measurements. */
import { existsSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { chromium } from 'playwright-core';

export const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

function setting(name) {
  if (process.env[name]) return process.env[name];
  const file = resolve(import.meta.dirname, '../../backend/.env');
  if (!existsSync(file)) return undefined;
  const line = readFileSync(file, 'utf-8')
    .split(/\r?\n/)
    .find((l) => l.startsWith(`${name}=`));
  return line?.slice(name.length + 1).trim();
}

export function credentials() {
  const username = setting('SYNCHRO_USERNAME') ?? setting('SEED_ANALYST_USERNAME');
  const password = setting('SYNCHRO_PASSWORD') ?? setting('SEED_ANALYST_PASSWORD');
  if (!username || !password) throw new Error('Set SYNCHRO_USERNAME and SYNCHRO_PASSWORD');
  return { username, password };
}

export async function connectApi(base) {
  let token;
  const call = async (method, path, body) => {
    const response = await fetch(`${base}/api${path}`, {
      method,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
    const text = await response.text();
    if (!response.ok) throw new Error(`${method} ${path}: ${response.status} ${text}`);
    return text ? JSON.parse(text) : undefined;
  };
  token = (await call('POST', '/auth/login', credentials())).access_token;
  return call;
}

/** Headless Edge on the real GPU. `uncapped` removes the 60 Hz limit, to compare costs. */
export async function openBrowser(web, { uncapped = false } = {}) {
  const args = ['--enable-gpu', '--ignore-gpu-blocklist'];
  if (process.platform === 'win32') args.push('--use-angle=d3d11');
  if (uncapped) args.push('--disable-gpu-vsync', '--disable-frame-rate-limit');
  const browser = await chromium.launch({
    channel: process.env.SHOTS_BROWSER ?? 'msedge',
    headless: true,
    args,
  });
  const page = await browser.newPage({ viewport: { width: 1600, height: 1000 } });
  const problems = new Set();
  const note = (text) => problems.add(text.replace(/token=[\w.-]+/g, 'token=…').slice(0, 240));
  page.on('pageerror', (e) => note(`pageerror: ${e.message}`));
  page.on('console', (m) => {
    const text = m.text();
    const expected = text.includes('Future Flag') || text.includes('before the connection');
    if (['error', 'warning'].includes(m.type()) && !expected) note(text);
  });
  const { username, password } = credentials();
  await page.goto(`${web}/login`);
  await page.getByLabel('Username').fill(username);
  await page.getByLabel('Password').fill(password);
  await page.getByRole('button', { name: 'Sign in' }).click();
  await page.getByRole('heading', { name: 'Dashboard' }).waitFor();
  return { browser, page, problems };
}

export const view = (page) => page.locator('[data-view="3d"]');

export async function open3d(page, web, runId) {
  await page.goto(`${web}/runs/${runId}`);
  await page.getByRole('button', { name: '3D', exact: true }).click();
  await view(page).locator('canvas').waitFor({ timeout: 60_000 });
  await sleep(2500);
}

export async function preset(page, name) {
  await page.getByRole('group', { name: 'Camera' }).getByRole('button', { name }).click();
  await sleep(1800); // the transition takes 1.1 s
}

/** The close-up button shows the junction's name once active; press until it is the one wanted. */
export async function junction(page, name) {
  const buttons = page.getByRole('group', { name: 'Camera' }).getByRole('button');
  for (let i = 0; i < 8; i += 1) {
    if ((await buttons.nth(2).innerText()) === name) break;
    await buttons.nth(2).click();
    await sleep(150);
  }
  await sleep(1800);
}

export async function rendererName(page) {
  return page.evaluate(() => {
    const gl = document.createElement('canvas').getContext('webgl2');
    const info = gl?.getExtension('WEBGL_debug_renderer_info');
    return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : 'unknown';
  });
}

/** Frames per second over `seconds`, and the 95th percentile frame time. */
export async function measure(page, seconds = 6) {
  return page.evaluate(
    (ms) =>
      new Promise((done) => {
        const gaps = [];
        let last = performance.now();
        const start = last;
        const tick = (now) => {
          gaps.push(now - last);
          last = now;
          if (now - start < ms) requestAnimationFrame(tick);
          else {
            gaps.sort((a, b) => a - b);
            done({
              fps: Math.round((gaps.length * 1000) / (now - start)),
              p95ms: Math.round(gaps[Math.floor(gaps.length * 0.95)] * 10) / 10,
              ...window.__synchro3d?.memory(),
            });
          }
        };
        requestAnimationFrame(tick);
      }),
    seconds * 1000,
  );
}

export const vehicleCount = async (page) =>
  Number((await view(page).innerText()).match(/Vehicles\s+(\d+)/)?.[1] ?? NaN);
