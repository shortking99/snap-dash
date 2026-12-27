"""Runs in GitHub Actions: pulls Snap stats, encrypts them into site/data.enc for the dashboard page."""
import os, json, base64, datetime, urllib.request, urllib.parse
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
# Every ad account on the dashboard. The first one is the main account: if it cannot be read the build stops.
ACCOUNTS = [('b8187878-54b5-4c21-aedd-c01bab6e6faa', 'Main (CLD)'), ('01745176-0a74-4176-8e6c-0be2933225a3', 'Account 1'),
            ('95dffd6e-536a-4afd-b319-a0db82b2d6fa', 'Account 2'), ('03d4f114-df44-484e-b3b9-7c6e88d9f675', 'Account 3')]
TZ = datetime.timezone(datetime.timedelta(hours=3))
CID = os.environ.get('SNAP_CLIENT_ID') or '3d0daea9-147a-431e-9fe1-c687fbbe48db'
def _key(salt): return PBKDF2HMAC(hashes.SHA256(), 32, salt, 100000).derive(os.environ['DASH_KEY'].encode())
def seal(b):
    salt, iv = os.urandom(16), os.urandom(12); return base64.b64encode(salt + iv + AESGCM(_key(salt)).encrypt(iv, b, None)).decode()
def unseal(t):
    raw = base64.b64decode(t); return AESGCM(_key(raw[:16])).decrypt(raw[16:28], raw[28:], None)
def oauth(form):
    form.update({'client_id': CID, 'client_secret': os.environ['SNAP_CLIENT_SECRET']})
    return json.load(urllib.request.urlopen('https://accounts.snapchat.com/login/oauth2/access_token', urllib.parse.urlencode(form).encode(), timeout=30))
code = os.environ.get('SNAP_CODE', '').strip()
if 'code=' in code: code = urllib.parse.parse_qs(urllib.parse.urlparse(code).query).get('code', [''])[0]
if code:
    r = oauth({'grant_type': 'authorization_code', 'code': code, 'redirect_uri': 'https://example.com/callback'})
    open('token.enc', 'w').write(seal(r['refresh_token'].encode())); print('new token saved')
else:
    rt = os.environ.get('SNAP_REFRESH_TOKEN') or (unseal(open('token.enc').read()).decode() if os.path.exists('token.enc') else None)
    if not rt: raise SystemExit('Not connected yet: run the workflow by hand and paste the Snap link with code=')
    r = oauth({'grant_type': 'refresh_token', 'refresh_token': rt})
    if r.get('refresh_token') and r['refresh_token'] != rt: open('token.enc', 'w').write(seal(r['refresh_token'].encode()))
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
def camp_stats(A, d):
    s, e = rng(d)
    j = get(f'https://adsapi.snapchat.com/v1/adaccounts/{A}/stats', {'granularity': 'TOTAL', 'breakdown': 'campaign', 'start_time': s, 'end_time': e, 'fields': F})
    out = {}
    for x in j['total_stats'][0]['total_stat'].get('breakdown_stats', {}).get('campaign', []):
        t = x['stats']
        if t.get('spend') or t.get('conversion_purchases'):
            out[x['id']] = [round(t.get('spend', 0) / 1e6, 2), t.get('conversion_purchases', 0), t.get('impressions', 0), t.get('swipes', 0)]
    return out
today, yday = now.date(), now.date() - datetime.timedelta(days=1)
def ksa_hour(t): return datetime.datetime.fromisoformat(t.replace('Z', '+00:00')).astimezone(TZ).isoformat()[:13]  # accounts can be in other time zones
def read_account(A):
    t, y = camp_stats(A, today), camp_stats(A, yday)
    camps = pages(f'/v1/adaccounts/{A}/campaigns', 'campaigns')
    sq = {}
    for s in pages(f'/v1/adaccounts/{A}/adsquads', 'adsquads'):
        if s['status'] == 'ACTIVE':
            sq.setdefault(s['campaign_id'], []).append([round(s.get('bid_micro', 0) / 1e6, 2), round(s.get('daily_budget_micro', 0) / 1e6, 2)])
    c = [{'id': c['id'], 'n': c['name'], 's': c['status'], 'sq': sq.get(c['id'], []), 'a': A} for c in camps if c['status'] == 'ACTIVE' or c['id'] in t or c['id'] in y]
    return c, t, y
def read_hours(A):
    s0, _ = rng(yday); _, e0 = rng(today)
    h = get(f'https://adsapi.snapchat.com/v1/adaccounts/{A}/stats', {'granularity': 'HOUR', 'start_time': s0, 'end_time': e0, 'fields': 'spend'})
    return [(ksa_hour(t['start_time']), t['stats'].get('spend', 0) / 1e6) for t in h['timeseries_stats'][0]['timeseries_stat']['timeseries']]
C, T, Y, H, ACC = [], {}, {}, {}, []
for i, (A, label) in enumerate(ACCOUNTS):
    info = {'id': A, 'n': label, 'err': ''}
    ACC.append(info)
    try: c, t, y = read_account(A)
    except Exception as ex:
        if i == 0: raise
        info['err'] = 'not read'; print(label, 'failed', ex); continue
    C += c; T.update(t); Y.update(y)
    try:
        for k, v in read_hours(A): H[k] = H.get(k, 0) + v
    except Exception as ex: info['err'] = 'hourly missing'; print(label, 'hourly failed', ex)
H = {k: round(v, 2) for k, v in H.items()}
data = json.dumps({'at': now.isoformat(timespec='seconds'), 'today': str(today), 'yday': str(yday), 'c': C, 't': T, 'y': Y, 'h': H, 'acc': ACC}, ensure_ascii=False).encode()
os.makedirs('site', exist_ok=True)
open('site/data.enc', 'w').write(seal(data))
import shutil; shutil.copy('index.html', 'site/index.html'); shutil.copy('guard.html', 'site/guard.html')
print('ok', sum(not a['err'] for a in ACC), 'of', len(ACC), 'accounts,', len(C), 'campaigns', sum(v[0] for v in T.values()), 'spend today')
