import { createRequire } from 'node:module';
import fs from 'node:fs/promises';
import path from 'node:path';

const require = createRequire(import.meta.url);
const automator = require('miniprogram-automator');
const { MATCH_BASE_URL: BASE, MATCH_WS: WS, MATCH_ORG_ID: ORG, MATCH_DEMAND_ID: DEMAND } = process.env;
const SHOTS = process.env.MATCH_SHOTS || 'docs/evidence';
const headers = { 'X-Org-Id': ORG, 'X-Operator-Id': 'staff-e2e', 'X-Operator-Role': 'staff' };
const call = async (method, url, body) => {
  const res = await fetch(BASE + url, { method, headers: { ...headers, 'Content-Type': 'application/json' }, body });
  const payload = await res.json();
  if (!res.ok) throw new Error(method + ' ' + url + ' http ' + res.status + ' ' + JSON.stringify(payload));
  return payload;
};
const page = async (miniProgram, url) => {
  const current = await miniProgram.reLaunch(url);
  for (let i = 0; i < 40; i += 1) {
    const data = await current.data();
    if (data.loaded) return data;
    await new Promise((r) => setTimeout(r, 250));
  }
  return current.data();
};

const refreshed = await call('POST', '/api/match/demands/' + DEMAND + '/recommendations/refresh');
console.log('STEP refresh recommended=' + refreshed.recommended + ' excluded=' + JSON.stringify(refreshed.excluded));
const recs = (await call('GET', '/api/match/demands/' + DEMAND + '/recommendations')).items;
if (recs.length < 3) throw new Error('expected at least 3 recommendations');
const miniProgram = await automator.connect({ wsEndpoint: WS });
await miniProgram.callWxMethod('setStorageSync', 'apiBase', BASE);
await fs.mkdir(SHOTS, { recursive: true });
const url = '/pages/messages/index?orgId=' + encodeURIComponent(ORG) + '&demandId=' + encodeURIComponent(DEMAND);

const before = await page(miniProgram, url);
console.log('STEP before_confirm items=' + before.items.length);
if (before.error || before.items.length !== 0) throw new Error('expected empty list before confirm');
await miniProgram.screenshot({ path: path.join(SHOTS, 'ac2-before-confirm.png') });

const approved = await call('POST', '/api/match/recommendations/approve', JSON.stringify({ recommendation_ids: recs.slice(0, 2).map((r) => r.id) }));
console.log('STEP approve approved=' + approved.approved + ' messages_created=' + approved.messages_created);
if (approved.approved !== 2 || approved.messages_created !== 2) throw new Error('approve did not create two messages');

const after = await page(miniProgram, url);
console.log('STEP after_confirm items=' + after.items.length);
if (after.items.length !== 2) throw new Error('expected two messages after confirm');
await miniProgram.screenshot({ path: path.join(SHOTS, 'ac2-after-confirm.png') });
console.log('RESULT: 4/4 automator checks passed');
await miniProgram.disconnect();
process.exit(0);
