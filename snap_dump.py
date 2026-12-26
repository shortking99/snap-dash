"""Read-only: hourly spend/purchases per campaign for the last N days, printed encrypted for guard_pub.pem."""
import os, sys, json, base64, zlib, datetime, time, urllib.request, urllib.parse, urllib.error
from concurrent.futures import ThreadPoolExecutor
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
def unseal(b64, pw):
    raw = base64.b64decode(b64.strip())
    return AESGCM(PBKDF2HMAC(hashes.SHA256(), 32, raw[:16], 100000).derive(pw.encode())).decrypt(raw[16:28], raw[28:], None).decode()
CID = os.environ.get('SNAP_CLIENT_ID') or '3d0daea9-147a-431e-9fe1-c687fbbe48db'
RT = os.environ.get('SNAP_REFRESH_TOKEN') or unseal(open('token.enc').read(), os.environ['DASH_KEY'])
H = {'Authorization': 'Bearer ' + json.load(urllib.request.urlopen('https://accounts.snapchat.com/login/oauth2/access_token', urllib.parse.urlencode(
    {'grant_type': 'refresh_token', 'client_id': CID, 'client_secret': os.environ['SNAP_CLIENT_SECRET'], 'refresh_token': RT}).encode(), timeout=30))['access_token']}
B = 'https://adsapi.snapchat.com'
def get(url, p=None):
    if p: url += '?' + urllib.parse.urlencode(p)
    for i in range(4):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=90))
        except urllib.error.HTTPError as e:
            err = f'{e.code} {e.read().decode()[:300]}'
            if e.code not in (429, 500, 502, 503): return {'err': err}
            time.sleep(2 ** i)
    return {'err': err}
def pages(path, key):
    out, url = [], B + path
    while url:
        j = get(url)
        if 'err' in j: raise SystemExit('read failed ' + j['err'])
        out += [x[key[:-1]] for x in j.get(key, [])]; url = j.get('paging', {}).get('next_link')
    return out
TZ = datetime.timezone(datetime.timedelta(hours=3)); now = datetime.datetime.now(TZ)
DAYS = int(sys.argv[1]) if len(sys.argv) > 1 else 5
d0 = datetime.datetime.combine(now.date(), datetime.time(), TZ)
iso = lambda d: d.isoformat(timespec='milliseconds')
out = {'at': iso(now), 'camps': {}, 'tests': {}}
jobs = []
for A in ['b8187878-54b5-4c21-aedd-c01bab6e6faa', '01745176-0a74-4176-8e6c-0be2933225a3', '95dffd6e-536a-4afd-b319-a0db82b2d6fa', '03d4f114-df44-484e-b3b9-7c6e88d9f675']:
    sq = {}
    for s in pages(f'/v1/adaccounts/{A}/adsquads?limit=1000', 'adsquads'): sq.setdefault(s['campaign_id'], []).append({k: s.get(k) for k in ('id', 'status', 'bid_micro', 'daily_budget_micro', 'updated_at', 'bid_strategy')})
    for c in pages(f'/v1/adaccounts/{A}/campaigns?limit=1000', 'campaigns'):
        out['camps'][c['id']] = {'a': A[:8], 'n': c['name'], 's': c['status'], 'u': c.get('updated_at'), 'cr': c.get('created_at'), 'sq': sq.get(c['id'], []), 'd': {}, 'h': {}}
    for i in range(DAYS):
        s = d0 - datetime.timedelta(days=i)
        j = get(f'{B}/v1/adaccounts/{A}/stats', {'granularity': 'TOTAL', 'breakdown': 'campaign', 'start_time': iso(s), 'end_time': iso(s + datetime.timedelta(days=1)), 'fields': 'spend,conversion_purchases'})
        if 'err' in j: print('day err', j['err'][:200]); continue
        for x in j['total_stats'][0]['total_stat'].get('breakdown_stats', {}).get('campaign', []):
            t = x['stats']
            if t.get('spend') or t.get('conversion_purchases'):
                out['camps'].setdefault(x['id'], {'a': A[:8], 'n': '?', 's': '?', 'sq': [], 'd': {}, 'h': {}})['d'][str(s.date())] = [t.get('spend', 0) / 1e6, t.get('conversion_purchases', 0)]
                jobs.append((x['id'], s))
    if A.startswith('b81'):
        for name, extra in {'hour_breakdown': {'granularity': 'HOUR'}, 'impression_time': {'granularity': 'TOTAL', 'action_report_time': 'impression'}, 'conversion_time': {'granularity': 'TOTAL', 'action_report_time': 'conversion'}}.items():
            p = {'breakdown': 'campaign', 'start_time': iso(d0), 'end_time': iso(now.replace(minute=0, second=0, microsecond=0)), 'fields': 'spend,conversion_purchases'}; p.update(extra)
            j = get(f'{B}/v1/adaccounts/{A}/stats', p); out['tests'][name] = j if 'err' in j else j
def hour(job):
    cid, s = job
    e = min(s + datetime.timedelta(days=1), now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1))
    j = get(f'{B}/v1/campaigns/{cid}/stats', {'granularity': 'HOUR', 'start_time': iso(s), 'end_time': iso(e), 'fields': 'spend,conversion_purchases'})
    if 'err' in j: return cid, s, j['err']
    return cid, s, [[t['start_time'][:13], t['stats'].get('spend', 0) / 1e6, t['stats'].get('conversion_purchases', 0)] for t in j['timeseries_stats'][0]['timeseries_stat']['timeseries']]
with ThreadPoolExecutor(6) as ex:
    for cid, s, r in ex.map(hour, jobs): out['camps'][cid]['h'][str(s.date())] = r
blob = zlib.compress(json.dumps(out, ensure_ascii=False).encode(), 9); k, iv = os.urandom(32), os.urandom(12)
pub = serialization.load_pem_public_key(open('guard_pub.pem', 'rb').read())
ek = pub.encrypt(k, padding.OAEP(padding.MGF1(hashes.SHA256()), hashes.SHA256(), None))
s = base64.b64encode(ek + iv + AESGCM(k).encrypt(iv, blob, None)).decode()
print('jobs', len(jobs))
for i in range(0, len(s), 4000): print('BLOB', s[i:i + 4000])
