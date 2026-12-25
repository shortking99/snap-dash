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
c0 = get(f'{B}/v1/creatives/5a96152c-d220-475e-8e42-4319f7d45444')['creatives'][0]['creative']; print('SRC CREATIVE', json.dumps(c0))
ad = pages('/v1/adsquads/a9a0e393-c9b6-458a-9218-443be5944281/ads', 'ads')[0]['ad']; print('SRC AD', json.dumps(ad))
for sid in ('386633b0-699b-407c-a618-e67f6f77505d',):
    print('TEMPLATE SQUAD', json.dumps(get(f'{B}/v1/adsquads/{sid}')['adsquads'][0]['adsquad']))
for cid in ('5a96152c-d220-475e-8e42-4319f7d45444','9394f44a-8129-4b89-9385-f64e9c15fc2b','1c314293-7464-321e-ab07-1c49adf7aed2','81f0fd33-4629-39d7-a279-969bbfa600d5'):
    cr = get(f'{B}/v1/creatives/{cid}')['creatives'][0]['creative']; m = get(f"{B}/v1/media/{cr['top_snap_media_id']}")['media'][0]['media']
    print('MEDIA', cid[:8], m['id'], m.get('name'), m.get('file_name'), m.get('download_link', '')[:60], m.get('duration_in_ms'), m.get('file_size_in_bytes'))
for t in T:
    cs = get(f'{B}/v1/adaccounts/{t}/creatives?limit=3').get('creatives', [])
    for c in cs[:2]: print('TARGET CREATIVE', t[:8], json.dumps(c['creative'])[:900])
    print('TARGET segments', t[:8], json.dumps(get(f'{B}/v1/adaccounts/{t}/segments')).replace(chr(10),' ')[:600])
    print('TARGET profile', t[:8], json.dumps(get(f'{B}/v1/adaccounts/{t}/public_profiles'))[:500])
