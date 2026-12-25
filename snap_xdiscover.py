"""Read-only: all-time spend/purchases per creative for chosen products. Prints a table, changes nothing."""
import os, sys, json, re, base64, datetime, collections, urllib.request, urllib.parse, urllib.error
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
def unseal(b64, pw):
    raw = base64.b64decode(b64.strip())
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=raw[:16], iterations=100000).derive(pw.encode())
    return AESGCM(key).decrypt(raw[16:28], raw[28:], None).decode()
CID = os.environ.get('SNAP_CLIENT_ID') or '3d0daea9-147a-431e-9fe1-c687fbbe48db'
RT = os.environ.get('SNAP_REFRESH_TOKEN') or unseal(open('token.enc').read(), os.environ['DASH_KEY'])
r = json.load(urllib.request.urlopen(urllib.request.Request('https://accounts.snapchat.com/login/oauth2/access_token',
    urllib.parse.urlencode({'grant_type': 'refresh_token', 'client_id': CID, 'client_secret': os.environ['SNAP_CLIENT_SECRET'], 'refresh_token': RT}).encode()), timeout=30))
H = {'Authorization': 'Bearer ' + r['access_token']}
B = 'https://adsapi.snapchat.com'
def get(url):
    for _ in range(3):
        try: return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=120))
        except urllib.error.HTTPError as e: err = e.read().decode()[:300]
    print('ERR', url[:120], err); return {}
def pages(path, key):
    out = []; url = B + path
    while url:
        j = get(url); out += j.get(key, []); url = j.get('paging', {}).get('next_link')
    return out
A = 'b8187878-54b5-4c21-aedd-c01bab6e6faa'
T = ['01745176-0a74-4176-8e6c-0be2933225a3','95dffd6e-536a-4afd-b319-a0db82b2d6fa','03d4f114-df44-484e-b3b9-7c6e88d9f675']
import re, datetime
for t in [A]+T:
    px = [(p['pixel']['id'][:8], p['pixel']['name']) for p in get(f'{B}/v1/adaccounts/{t}/pixels').get('pixels', [])]
    print('PIXELS', t[:8], px)
    j = get(f'{B}/v1/adaccounts/{t}/members'); print('  members', json.dumps(j)[:300])
camps = [c['campaign'] for c in pages(f'/v1/adaccounts/{A}/campaigns?limit=1000', 'campaigns')]
wk = [c for c in camps if re.search('workout|SA050201', c['name'], re.I) and c['status'] == 'ACTIVE']
print('ACTIVE workout campaigns', [(c['id'][:8], c['name']) for c in wk])
ad2 = {}
for c in wk:
    for a in pages(f"/v1/campaigns/{c['id']}/ads?limit=1000", 'ads'):
        a = a['ad']; ad2[a['id']] = (a['creative_id'], a['name'], c['name'], a['ad_squad_id'], a['status'])
for lbl, d0 in (('since Dec 20', '2026-12-20'), ('since Dec 1', '2026-12-01')):
    q = urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'ad', 'fields': 'spend,conversion_purchases', 'start_time': f'{d0}T00:00:00.000+03:00', 'end_time': '2026-12-26T00:00:00.000+03:00'})
    rows = get(f'{B}/v1/adaccounts/{A}/stats?{q}')['total_stats'][0]['total_stat']['breakdown_stats']['ad']
    print('---', lbl)
    for x in sorted(rows, key=lambda x: -x['stats'].get('conversion_purchases', 0)):
        if x['id'] in ad2:
            v = ad2[x['id']]; s = x['stats'].get('spend', 0) / 1e6; n = x['stats'].get('conversion_purchases', 0)
            if s > 5: print(v[0][:8], v[4], v[1][:30], '|', v[2][:35], f'${s:.1f}', n, f'cpa {s/n:.2f}' if n else '')
