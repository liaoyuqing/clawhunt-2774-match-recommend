import { createRequire } from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';

const require = createRequire(import.meta.url);
const automator = require('miniprogram-automator');

const BASE = process.env.MATCH_BASE_URL;
const WS = process.env.MATCH_WS;
const ORG = process.env.MATCH_ORG_ID;
const DEMAND = process.env.MATCH_DEMAND_ID;
const SHOTS = process.env.MATCH_SHOTS || 'docs/evidence';

if (!ORG || !DEMAND || !BASE || !WS) {
  console.error('FAIL missing MATCH_ORG_ID / MATCH_DEMAND_ID / MATCH_BASE_URL / MATCH_WS');
  process.exit(2);
}

const headers = { 'X-Org-Id': ORG, 'X-Operator-Id': 'staff-e2e', 'X-Operator-Role': 'staff' };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function listRecommendations() {
  const res = await fetch(BASE + '/api/match/demands/' + DEMAND + '/recommendations', { headers });
  if (!res.ok) throw new Error('list http ' + res.status);
  return (await res.json()).items || [];
}

async function approve(ids) {
  const res = await fetch(BASE + '/api/match/recommendations/approve', {
    method: 'POST',
    headers: { ...headers, 'Content-Type': 'application/json' },
    body: JSON.stringify({ recommendation_ids: ids }),
  });
  const body = await res.json();
  if (!res.ok) throw new Error('approve http ' + res.status + ' ' + JSON.stringify(body));
  return body;
}

async function loadPage(miniProgram, url) {
  const page = await miniProgram.reLaunch(url);
  for (let i = 0; i < 40; i += 1) {
    const data = await page.data();
    if (data.loaded) return data;
    await sleep(250);
  }
  return await page.data();
}

const url = '/pages/messages/index?orgId=' + encodeURIComponent(ORG) + '&demandId=' + encodeURIComponent(DEMAND);

async function refreshRecommendations() {
  const res = await fetch(BASE + '/api/match/demands/' + DEMAND + '/recommendations/refresh', { method: 'POST', headers });
  if (!res.ok) throw new Error('refresh http ' + res.status);
  return await res.json();
}

const refreshBody = await refreshRecommendations();
console.log('STEP refresh recommended=' + refreshBody.recommended + ' excluded=' + JSON.stringify(refreshBody.excluded));
const recs = await listRecommendations();
console.log('STEP backend recommendations=' + recs.length);
if (recs.length < 3) { console.error('FAIL expected at least 3 recommendations'); process.exit(1); }

const miniProgram = await automator.connect({ wsEndpoint: WS });
await miniProgram.callWxMethod('setStorageSync', 'apiBase', BASE);
console.log('STEP automator connected, api base injected by storage');
await fs.mkdir(SHOTS, { recursive: true });

const before = await loadPage(miniProgram, url);
console.log('STEP before_confirm items=' + before.items.length + ' error=' + (before.error || ''));
if (before.error) { console.error('FAIL page error: ' + before.error); process.exit(1); }
if (before.items.length !== 0) { console.error('FAIL expected empty message list before confirm'); process.exit(1); }
await miniProgram.screenshot({ path: path.join(SHOTS, 'ac2-before-confirm.png') });

const approved = await approve(recs.slice(0, 2).map((r) => r.id));
console.log('STEP approve approved=' + approved.approved + ' messages_created=' + approved.messages_created);
if (approved.approved !== 2 || approved.messages_created !== 2) { console.error('FAIL approve did not create two messages'); process.exit(1); }

const after = await loadPage(miniProgram, url);
console.log('STEP after_confirm items=' + after.items.length);
if (after.items.length !== 2) { console.error('FAIL expected two messages after confirm'); process.exit(1); }
await miniProgram.screenshot({ path: path.join(SHOTS, 'ac2-after-confirm.png') });

const titles = after.items.map((m) => m.title);
console.log('STEP message_titles ' + JSON.stringify(titles));
console.log('RESULT: 4/4 automator checks passed');
await miniProgram.disconnect();
process.exit(0);
