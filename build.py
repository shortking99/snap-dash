"""Runs in GitHub Actions: pulls Snap stats, encrypts them into site/data.enc for the dashboard page."""
import os, json, base64, datetime, urllib.request, urllib.parse
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
A = os.environ.get('SNAP_AD_ACCOUNT', 'b8187878-54b5-4c21-aedd-c01bab6e6faa')
TZ = datetime.timezone(datetime.timedelta(hours=3))
r = json.load(urllib.request.urlopen('https://accounts.snapchat.com/login/oauth2/access_token', urllib.parse.urlencode({
    'grant_type': 'refresh_token', 'client_id': os.environ['SNAP_CLIENT_ID'], 'client_secret': os.environ['SNAP_CLIENT_SECRET'],
    'refresh_token': os.environ['SNAP_REFRESH_TOKEN']}).encode(), timeout=30))
TOK = r['access_token']
def get(url, params=None):
    if params: url += '?' + urllib.parse.urlencode(params)
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={'Authorization': 'Bearer ' + TOK}), timeout=60))
def pages(path, key):
    out, j = [], get('https://adsapi.snapchat.com' + path)
    while True:
        out += [x[key[:-1]] for x in j.get(key, [])]
        n = j.get('paging', {}).get('next_link')
        if not n: return out
        j = get(n)
now = datetime.datetime.now(TZ)
def rng(d):
    s = datetime.datetime.combine(d, datetime.time(), TZ); return s.isoformat(timespec='milliseconds'), (s + datetime.timedelta(days=1)).isoformat(timespec='milliseconds')
F = 'impressions,swipes,spend,conversion_purchases'
def camp_stats(d):
    s, e = rng(d)
    j = get(f'https://adsapi.snapchat.com/v1/adaccounts/{A}/stats', {'granularity': 'TOTAL', 'breakdown': 'campaign', 'start_time': s, 'end_time': e, 'fields': F})
    out = {}
    for x in j['total_stats'][0]['total_stat'].get('breakdown_stats', {}).get('campaign', []):
        t = x['stats']
        if t.get('spend') or t.get('conversion_purchases'):
            out[x['id']] = [round(t.get('spend', 0) / 1e6, 2), t.get('conversion_purchases', 0), t.get('impressions', 0), t.get('swipes', 0)]
    return out
today, yday = now.date(), now.date() - datetime.timedelta(days=1)
T, Y = camp_stats(today), camp_stats(yday)
camps = pages(f'/v1/adaccounts/{A}/campaigns', 'campaigns')
sq = {}
for s in pages(f'/v1/adaccounts/{A}/adsquads', 'adsquads'):
    if s['status'] == 'ACTIVE':
        sq.setdefault(s['campaign_id'], []).append([round(s.get('bid_micro', 0) / 1e6, 2), round(s.get('daily_budget_micro', 0) / 1e6, 2)])
C = [{'id': c['id'], 'n': c['name'], 's': c['status'], 'sq': sq.get(c['id'], [])} for c in camps if c['status'] == 'ACTIVE' or c['id'] in T or c['id'] in Y]
s0, _ = rng(yday); _, e0 = rng(today)
H = {}
try:
    h = get(f'https://adsapi.snapchat.com/v1/adaccounts/{A}/stats', {'granularity': 'HOUR', 'start_time': s0, 'end_time': e0, 'fields': 'spend'})
    for t in h['timeseries_stats'][0]['timeseries_stat']['timeseries']:
        H[t['start_time'][:13]] = round(t['stats'].get('spend', 0) / 1e6, 2)
except Exception as ex: print('hourly failed', ex)
data = json.dumps({'at': now.isoformat(timespec='seconds'), 'today': str(today), 'yday': str(yday), 'c': C, 't': T, 'y': Y, 'h': H}, ensure_ascii=False).encode()
salt, iv = os.urandom(16), os.urandom(12)
key = PBKDF2HMAC(hashes.SHA256(), 32, salt, 100000).derive(os.environ['DASH_KEY'].encode())
blob = salt + iv + AESGCM(key).encrypt(iv, data, None)
os.makedirs('site', exist_ok=True)
open('site/data.enc', 'w').write(base64.b64encode(blob).decode())
import shutil; shutil.copy('index.html', 'site/index.html')
print('ok', len(C), 'campaigns', sum(v[0] for v in T.values()), 'spend today')
