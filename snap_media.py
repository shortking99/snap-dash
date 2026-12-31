"""Read-only: lists newest media and one template creative."""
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
med = [m['media'] for m in pages(f'/v1/adaccounts/{A}/media?limit=1000', 'media')]
med.sort(key=lambda m: m.get('created_at',''), reverse=True)
print('media total', len(med))
for m in med[:int(json.load(open(sys.argv[1])).get("list_media", 0))]:
    print('MEDIA', m['id'], m.get('created_at','')[:19], m.get('type'), m.get('media_status'), repr(m.get('name')), m.get('duration_in_ms'))
ops = json.load(open(sys.argv[1]))
for ad in ops.get('template_ads', []):
    a = get(f'{B}/v1/ads/{ad}')['ads'][0]['ad']
    cr = get(f"{B}/v1/creatives/{a['creative_id']}")
    c0 = cr['creatives'][0]['creative']
    print('TC', ad[:8], a['name'], '|', c0['headline'], '|', c0['brand_name'], c0['call_to_action'], c0['top_snap_media_id'], c0['web_view_properties']['url'])
for cid in ops.get('campaigns', []):
    for a in pages(f'/v1/campaigns/{cid}/ads', 'ads'):
        a = a['ad']; c0 = get(f"{B}/v1/creatives/{a['creative_id']}")['creatives'][0]['creative']
        print('LIVE', cid[:8], a['name'], a['status'], '|', c0['headline'], '|', c0['web_view_properties']['url'])
for crid in ops.get('creatives', []):
    c0 = get(f"{B}/v1/creatives/{crid}")['creatives'][0]['creative']
    m = get(f"{B}/v1/media/{c0['top_snap_media_id']}")
    m0 = m.get('media', [{}])[0].get('media', {}) if m else {}
    print('CREA', crid, '|', c0.get('name'), '|', c0.get('headline'), '|', c0['top_snap_media_id'], m0.get('name'), m0.get('duration_in_ms'), m0.get('file_size_in_bytes'), '|', c0['web_view_properties']['url'], '|', c0.get('review_status'), c0.get('review_status_details'))
