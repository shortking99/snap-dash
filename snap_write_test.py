"""Harmless Snap write test: re-save an already PAUSED campaign as PAUSED (no real change). Prints no secrets."""
import os, json, urllib.request, urllib.parse, urllib.error
A = 'b8187878-54b5-4c21-aedd-c01bab6e6faa'
CID = '5556fa8f-db01-4f7f-b9f8-8b1073eb4c2b'
import base64
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
def unseal(b64, pw):
    raw = base64.b64decode(b64.strip())
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=raw[:16], iterations=100000).derive(pw.encode())
    return AESGCM(key).decrypt(raw[16:28], raw[28:], None).decode()
os.environ.setdefault('SNAP_CLIENT_ID', '3d0daea9-147a-431e-9fe1-c687fbbe48db')
if not os.environ.get('SNAP_CLIENT_ID'): os.environ['SNAP_CLIENT_ID'] = '3d0daea9-147a-431e-9fe1-c687fbbe48db'
if not os.environ.get('SNAP_REFRESH_TOKEN'):
    os.environ['SNAP_REFRESH_TOKEN'] = unseal(open('token.enc').read(), os.environ['DASH_KEY'])
for k in ('SNAP_CLIENT_ID', 'SNAP_CLIENT_SECRET', 'SNAP_REFRESH_TOKEN'):
    print(k, 'set' if os.environ.get(k) else 'EMPTY', len(os.environ.get(k, '')))
try:
    r = json.load(urllib.request.urlopen(urllib.request.Request('https://accounts.snapchat.com/login/oauth2/access_token',
        urllib.parse.urlencode({'grant_type': 'refresh_token', 'client_id': os.environ.get('SNAP_CLIENT_ID', ''),
        'client_secret': os.environ.get('SNAP_CLIENT_SECRET', ''), 'refresh_token': os.environ.get('SNAP_REFRESH_TOKEN', '')}).encode()), timeout=30))
except urllib.error.HTTPError as e:
    print('TOKEN HTTP', e.code, e.read().decode()[:400]); raise SystemExit(1)
tok = r['access_token']
print('token ok; scope =', r.get('scope'))
H = {'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'}
def call(m, url, body=None):
    req = urllib.request.Request(url, method=m, headers=H, data=json.dumps(body).encode() if body is not None else None)
    try:
        return 200, json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:1500]
c, j = call('GET', f'https://adsapi.snapchat.com/v1/campaigns/{CID}')
print('GET', c)
camp = j['campaigns'][0]['campaign']
print('before: status =', camp['status'], 'name =', camp['name'])
assert camp['status'] == 'PAUSED', 'refusing to test on a non-paused campaign'
c, j = call('PUT', f'https://adsapi.snapchat.com/v1/adaccounts/{A}/campaigns', {'campaigns': [camp]})
print('PUT', c)
print(json.dumps(j)[:800] if c == 200 else j)
c, j = call('GET', f'https://adsapi.snapchat.com/v1/campaigns/{CID}')
print('after: status =', j['campaigns'][0]['campaign']['status'])
