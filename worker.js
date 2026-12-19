// Free Snap connector for Claude (Cloudflare Worker, read-only).
// Secrets to set in Cloudflare: SNAP_CLIENT_SECRET, DASH_KEY. Connector URL: https://<worker>.workers.dev/mcp/<DASH_KEY>
const CID = '3d0daea9-147a-431e-9fe1-c687fbbe48db';
const TOKEN_URL = 'https://raw.githubusercontent.com/shortking99/snap-dash/main/token.enc';
const API = 'https://adsapi.snapchat.com';
let cache = { tok: null, exp: 0 };
async function unseal(b64, pass) {
  const raw = Uint8Array.from(atob(b64.trim()), c => c.charCodeAt(0));
  const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(pass), 'PBKDF2', false, ['deriveKey']);
  const k = await crypto.subtle.deriveKey({ name: 'PBKDF2', salt: raw.slice(0, 16), iterations: 100000, hash: 'SHA-256' }, base, { name: 'AES-GCM', length: 256 }, false, ['decrypt']);
  return new TextDecoder().decode(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: raw.slice(16, 28) }, k, raw.slice(28)));
}
async function token(env) {
  if (cache.tok && Date.now() < cache.exp) return cache.tok;
  const rt = await unseal(await (await fetch(TOKEN_URL, { cf: { cacheTtl: 300 } })).text(), env.DASH_KEY);
  const r = await (await fetch('https://accounts.snapchat.com/login/oauth2/access_token', { method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ grant_type: 'refresh_token', client_id: CID, client_secret: env.SNAP_CLIENT_SECRET, refresh_token: rt }) })).json();
  if (!r.access_token) throw new Error('Snap sign-in failed');
  cache = { tok: r.access_token, exp: Date.now() + (r.expires_in - 120) * 1000 };
  return cache.tok;
}
async function snap(env, path, params) {
  let url = API + path + (params ? '?' + new URLSearchParams(params) : ''), out = null;
  for (let g = 0; g < 20 && url; g++) {
    const j = await (await fetch(url, { headers: { Authorization: 'Bearer ' + await token(env) } })).json();
    if (j.request_status === 'ERROR') throw new Error(j.debug_message || j.display_message || 'Snap error');
    if (!out) out = j; else for (const k in j) if (Array.isArray(j[k]) && Array.isArray(out[k])) out[k].push(...j[k]);
    url = j.paging && j.paging.next_link;
  }
  return out;
}
const day = (d, add) => { const t = new Date(d + 'T00:00:00+03:00'); t.setUTCDate(t.getUTCDate() + add); return t.toISOString().slice(0, 10) + 'T00:00:00.000+03:00'; };
const TOOLS = [
  { name: 'list_campaigns', description: 'List campaigns of an ad account', inputSchema: { type: 'object', properties: { account_id: { type: 'string' } }, required: ['account_id'] } },
  { name: 'list_ad_squads', description: 'List ad squads (ad account or one campaign)', inputSchema: { type: 'object', properties: { account_id: { type: 'string' }, campaign_id: { type: 'string' } } } },
  { name: 'list_ads', description: 'List ads of a campaign', inputSchema: { type: 'object', properties: { campaign_id: { type: 'string' } }, required: ['campaign_id'] } },
  { name: 'stats', description: 'Stats. level: account|campaign|adsquad. breakdown: campaign|adsquad|ad (optional). granularity: TOTAL|DAY|HOUR. Dates YYYY-MM-DD in KSA time, end inclusive.', inputSchema: { type: 'object', properties: { level: { type: 'string' }, id: { type: 'string' }, breakdown: { type: 'string' }, granularity: { type: 'string' }, start_date: { type: 'string' }, end_date: { type: 'string' }, fields: { type: 'string' } }, required: ['level', 'id', 'start_date', 'end_date'] } }
];
async function call(env, name, a) {
  if (name === 'list_campaigns') return (await snap(env, `/v1/adaccounts/${a.account_id}/campaigns`)).campaigns.map(x => { const c = x.campaign; return { id: c.id, name: c.name, status: c.status, delivery_status: c.delivery_status || [] }; });
  if (name === 'list_ad_squads') return (await snap(env, a.campaign_id ? `/v1/campaigns/${a.campaign_id}/adsquads` : `/v1/adaccounts/${a.account_id}/adsquads`)).adsquads.map(x => { const s = x.adsquad; return { id: s.id, campaign_id: s.campaign_id, name: s.name, status: s.status, delivery_status: s.delivery_status || [], bid_micro: s.bid_micro, daily_budget_micro: s.daily_budget_micro }; });
  if (name === 'list_ads') return (await snap(env, `/v1/campaigns/${a.campaign_id}/ads`)).ads.map(x => ({ id: x.ad.id, name: x.ad.name, status: x.ad.status, creative_id: x.ad.creative_id }));
  if (name === 'stats') {
    const lv = { account: 'adaccounts', campaign: 'campaigns', adsquad: 'adsquads' }[a.level];
    const p = { granularity: a.granularity || 'TOTAL', start_time: day(a.start_date, 0), end_time: day(a.end_date, 1), fields: a.fields || (a.level === 'account' && !a.breakdown ? 'spend' : 'impressions,swipes,spend,conversion_purchases') };
    if (a.breakdown) p.breakdown = a.breakdown;
    return await snap(env, `/v1/${lv}/${a.id}/stats`, p);
  }
  throw new Error('Unknown tool ' + name);
}
export default {
  async fetch(req, env) {
    const u = new URL(req.url);
    if (!env.DASH_KEY || u.pathname !== '/mcp/' + env.DASH_KEY) return new Response('Not found', { status: 404 });
    if (req.method === 'GET') return new Response('Snap connector OK', { status: 200 });
    if (req.method !== 'POST') return new Response(null, { status: 405 });
    const msg = await req.json();
    const one = async m => {
      if (m.id === undefined) return null;
      const ok = result => ({ jsonrpc: '2.0', id: m.id, result });
      try {
        if (m.method === 'initialize') return ok({ protocolVersion: m.params?.protocolVersion || '2025-03-26', capabilities: { tools: {} }, serverInfo: { name: 'snap-free', version: '1.0' } });
        if (m.method === 'ping') return ok({});
        if (m.method === 'tools/list') return ok({ tools: TOOLS });
        if (m.method === 'tools/call') return ok({ content: [{ type: 'text', text: JSON.stringify(await call(env, m.params.name, m.params.arguments || {})) }] });
        return { jsonrpc: '2.0', id: m.id, error: { code: -32601, message: 'Method not found' } };
      } catch (e) { return ok({ content: [{ type: 'text', text: 'Error: ' + e.message }], isError: true }); }
    };
    const res = Array.isArray(msg) ? (await Promise.all(msg.map(one))).filter(Boolean) : await one(msg);
    if (!res || (Array.isArray(res) && !res.length)) return new Response(null, { status: 202 });
    return new Response(JSON.stringify(res), { headers: { 'Content-Type': 'application/json' } });
  }
};
