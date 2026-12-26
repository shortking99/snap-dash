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
for AC in ['b8187878-54b5-4c21-aedd-c01bab6e6faa','01745176-0a74-4176-8e6c-0be2933225a3','95dffd6e-536a-4afd-b319-a0db82b2d6fa','03d4f114-df44-484e-b3b9-7c6e88d9f675']:
    camps = {c['campaign']['id']: c['campaign'] for c in pages(f"/v1/adaccounts/{AC}/campaigns?limit=1000", 'campaigns')}
    for s in pages(f"/v1/adaccounts/{AC}/adsquads?limit=1000", 'adsquads'):
        s = s['adsquad']; c = camps.get(s['campaign_id'], {})
        if s['status'] == 'ACTIVE' and c.get('status') == 'ACTIVE':
            print('SQ', AC[:8], s['campaign_id'][:8], 'sq', s['id'][:8], '|', (c.get('name') or '')[:60], '| bud', int(s.get('daily_budget_micro') or 0)/1e6, '| bid', int(s.get('bid_micro') or 0)/1e6)
print('DONE')
