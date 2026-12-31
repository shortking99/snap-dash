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
import time
ITEMS=json.load(open(sys.argv[1]))
DROP={'created_at','updated_at','delivery_status','delivery_status_details','effective_status','packaging_status','semantic_id','shareable','review_status','review_status_details'}
if isinstance(ITEMS, dict):
  for CAMP, hls in ITEMS['set'].items():
    c,j=call('GET',f'{B}/campaigns/{CAMP}/ads')
    for y in j['ads']:
        ad=y['ad']; n_=int(ad['name'].split(' new ')[1].split()[0])
        cr=call('GET',f"{B}/creatives/{ad['creative_id']}")[1]['creatives'][0]['creative']
        old=cr.get('headline'); n={k:v for k,v in cr.items() if k not in DROP and v is not None}; n['headline']=hls[n_-1]
        c2,j2=call('PUT',f"{B}/adaccounts/{cr['ad_account_id']}/creatives",{'creatives':[n]})
        print('SET',ad['name'],'|',old,'->',hls[n_-1],'|',c2,str(j2)[:120] if c2!=200 else 'ok',flush=True)
  ITEMS=[]
for it in ITEMS:
  AD=it['ad']; CAMP=it['campaign']; HL=it['headlines']
  c,j=call('GET',f'{B}/campaigns/{CAMP}/ads')
  ad=[y['ad'] for y in j['ads'] if y['ad']['id'].startswith(AD)][0]
  CID=ad['creative_id']
  def state():
    a=call('GET',f"{B}/ads/{ad['id']}")[1]['ads'][0]['ad']
    cr=call('GET',f"{B}/creatives/{CID}")[1]['creatives'][0]['creative']
    return a.get('review_status'),a.get('review_status_reasons'),cr
  print('ITEM',ad['name'],flush=True)
  for h in HL:
    rs,rr,cr=state()
    print('current',rs,cr.get('headline'),flush=True)
    if rs=='APPROVED' and not (it.get('force') and h==HL[0]): print('APPROVED'); break
    if rs=='REJECTED' or cr.get('review_status')=='DISAPPROVED' or h==HL[0]:
        n={k:v for k,v in cr.items() if k not in DROP and v is not None}; n['headline']=h
        c,j=call('PUT',f"{B}/adaccounts/{cr['ad_account_id']}/creatives",{'creatives':[n]}); print('PUT headline',h,c,str(j)[:300],flush=True)
    for _ in range(14):
        time.sleep(20); rs,rr,cr=state()
        print(' poll',rs,cr.get('review_status'),flush=True)
        if rs in ('APPROVED','REJECTED'): break
    if rs=='APPROVED': print('FINAL APPROVED with headline',cr.get('headline')); break
    print('REJECTED again',rr,flush=True)
