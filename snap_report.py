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

import re
def info(A, names):
    camps = [c['campaign'] for c in pages(f'/v1/adaccounts/{A}/campaigns?limit=1000', 'campaigns')]
    q = urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'ad', 'fields': 'spend,conversion_purchases', 'start_time': '2026-12-24T00:00:00.000+03:00', 'end_time': '2026-12-26T00:00:00.000+03:00'})
    try: rows = get(f'{B}/v1/adaccounts/{A}/stats?{q}')['total_stats'][0]['total_stat']['breakdown_stats']['ad']
    except Exception: rows = []
    st = {x['id']: (x['stats'].get('spend', 0) / 1e6, x['stats'].get('conversion_purchases', 0)) for x in rows}
    for c in camps:
        if c['status'] != 'ACTIVE' and A.startswith('b8187878'): continue
        for a in pages(f"/v1/campaigns/{c['id']}/ads?limit=1000", 'ads'):
            a = a['ad']
            if re.search(names, a['name']) and (c['status'] == 'ACTIVE' or A[:8] != 'b8187878'):
                cr = get(f"{B}/v1/creatives/{a['creative_id']}")['creatives'][0]['creative']
                print('AD', A[:8], c['name'][:40], '|', a['name'], '| camp', c['id'], '| creative', a['creative_id'], '| media', cr.get('top_snap_media_id'), st.get(a['id']))
info('b8187878-54b5-4c21-aedd-c01bab6e6faa', r'^(steam [134] - CLD|doulab 3 - CLD|oil 4 test 2 - CLD|layer 4 test 2 - CLD)$')
info('03d4f114-df44-484e-b3b9-7c6e88d9f675', r'.')
