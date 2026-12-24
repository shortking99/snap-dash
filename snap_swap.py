"""Apply a small list of approved Snap changes (pause campaign, set campaign ACTIVE, adjust ad squad bid). Prints no secrets."""
import os, sys, json, base64, urllib.request, urllib.parse, urllib.error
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
H = {'Authorization': 'Bearer ' + r['access_token'], 'Content-Type': 'application/json'}
def call(m, url, body=None):
    req = urllib.request.Request(url, method=m, headers=H, data=json.dumps(body).encode() if body is not None else None)
    try: return 200, json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:1200]
B = 'https://adsapi.snapchat.com/v1'
DROP = {'id','created_at','updated_at','delivery_status','delivery_status_details','effective_status','review_status','review_status_details'}
for s in json.load(open(sys.argv[1])):
    c, j = call('GET', f"{B}/adsquads/{s['squad']}/ads")
    ads = [a['ad'] for a in j['ads']]
    old = [a for a in ads if a['creative_id'] == s['pause_creative']]
    ta = ads[0]
    ad = {k: v for k, v in ta.items() if k not in DROP and v is not None}; ad['creative_id'] = s['new_creative']; ad['name'] = s['name']; ad['status'] = 'ACTIVE'
    c, j = call('POST', f"{B}/adsquads/{s['squad']}/ads", {'ads': [ad]})
    ok = c == 200 and j['ads'][0].get('sub_request_status') == 'SUCCESS'
    print('NEW AD', s['name'], 'OK' if ok else ('FAIL %s %s' % (c, json.dumps(j)[:600])))
    if not ok: continue
    for o in old:
        o['status'] = 'PAUSED'; [o.pop(k, None) for k in DROP - {'id'}]
        c, j = call('PUT', f"{B}/adsquads/{s['squad']}/ads", {'ads': [o]})
        print('PAUSE', o['id'][:8], c, j['ads'][0]['sub_request_status'] if c == 200 else j)
