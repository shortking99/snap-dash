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
camps = [c['campaign'] for c in pages(f'/v1/adaccounts/{A}/campaigns?limit=1000', 'campaigns')]
q = urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'ad', 'fields': 'spend,conversion_purchases', 'start_time': '2026-12-25T00:00:00.000+03:00', 'end_time': '2026-12-26T00:00:00.000+03:00'})
rows = get(f'{B}/v1/adaccounts/{A}/stats?{q}')['total_stats'][0]['total_stat']['breakdown_stats']['ad']
st = {x['id']: (x['stats'].get('spend', 0) / 1e6, x['stats'].get('conversion_purchases', 0)) for x in rows}
want = {i for i, (s, o) in st.items() if o >= 1 and s / o < 5}
print('winners', len(want))
cc = {}
for c in camps:
    if not any(True for _ in [0]): pass
for c in camps:
    cs = [i for i in want]
    break
# map ads only for campaigns with spend today
import re
spent_c = set()
q2 = urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'campaign', 'fields': 'spend', 'start_time': '2026-12-25T00:00:00.000+03:00', 'end_time': '2026-12-26T00:00:00.000+03:00'})
for x in get(f'{B}/v1/adaccounts/{A}/stats?{q2}')['total_stats'][0]['total_stat']['breakdown_stats']['campaign']:
    if x['stats'].get('spend', 0) > 0: spent_c.add(x['id'])
for c in camps:
    if c['id'] not in spent_c: continue
    for a in pages(f"/v1/campaigns/{c['id']}/ads?limit=1000", 'ads'):
        a = a['ad']
        if a['id'] in want:
            cr = get(f"{B}/v1/creatives/{a['creative_id']}")
            try: crn = cr['creatives'][0]['creative']; nm = crn.get('name'); mid = crn.get('top_snap_media_id')
            except Exception: nm = mid = None
            s, o = st[a['id']]
            print('AD', a['id'][:8], '|', c['name'][:45], '|', a['name'][:40], '| creative', a['creative_id'][:8], nm, mid, f'| ${s:.2f} {o}ord cpa {s/o:.2f}')
