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
CAMP='7a635a70-3e4a-47c5-8ad1-453e53d50324'; NEW='remix - steam - target - SA030107TAG799 - CLD'
DROPK=('delivery_status','effective_status','created_at','updated_at','delivery_status_details','creation_state','targeting_reach_status')
c,j=call('GET',f'{B}/campaigns/{CAMP}'); o=j['campaigns'][0]['campaign']; o['name']=NEW
[o.pop(k,None) for k in DROPK]
c,j=call('PUT',f"{B}/adaccounts/{o['ad_account_id']}/campaigns",{'campaigns':[o]}); print('CAMP',c,str(j)[:200])
c,j=call('GET',f'{B}/campaigns/{CAMP}/adsquads')
for x in j['adsquads']:
    q=x['adsquad']; q['name']=NEW+' sq'; [q.pop(k,None) for k in DROPK]
    c,j2=call('PUT',f"{B}/campaigns/{CAMP}/adsquads",{'adsquads':[q]}); print('SQUAD',c,str(j2)[:200])
    c,j3=call('GET',f"{B}/adsquads/{q['id']}/ads")
    for y in j3['ads']:
        a=y['ad']; a['name']=a['name'].replace('steam steam','remix steam').replace(' test 3','')
        [a.pop(k,None) for k in DROPK]
        c,j4=call('PUT',f"{B}/adsquads/{q['id']}/ads",{'ads':[a]}); print('AD',a['name'],c,str(j4)[:120])
c,j=call('GET',f'{B}/campaigns/{CAMP}'); n=j['campaigns'][0]['campaign']; print('now',n['name'],n['status'])
c,j=call('GET',f'{B}/campaigns/{CAMP}/adsquads'); print([(x['adsquad']['name'],x['adsquad']['status']) for x in j['adsquads']])
c,j=call('GET',f'{B}/campaigns/{CAMP}/ads'); print([(x['ad']['name'],x['ad']['status']) for x in j['ads']])
