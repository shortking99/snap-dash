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
import re
def get(u):
    c,j=call('GET',u); return j if c==200 else {}
def pages(path,key):
    out=[]; url=B+path
    while url:
        j=get(url); out+=j.get(key,[]); url=j.get('paging',{}).get('next_link')
    return out
ACC=['b8187878-54b5-4c21-aedd-c01bab6e6faa','01745176-0a74-4176-8e6c-0be2933225a3','95dffd6e-536a-4afd-b319-a0db82b2d6fa','03d4f114-df44-484e-b3b9-7c6e88d9f675']
from concurrent.futures import ThreadPoolExecutor
def chk(args):
    c,a=args
    try:
        cr=get(f"{B}/creatives/{a['creative_id']}").get('creatives',[{}])[0].get('creative',{})
        rs=a.get('review_status'); crs=cr.get('review_status')
        if 'REJ' in (str(rs)+str(crs)).upper() or 'REJ' in str(a.get('status')).upper():
            mid=cr.get('top_snap_media_id'); mn=get(f'{B}/media/{mid}').get('media',[{}])[0].get('media',{}).get('name') if mid else None
            return ('REJ',c['name'],'|',c['id'][:8],c['status'],'| ad',a['name'],a['id'][:8],a['status'],'| ad_review',rs,a.get('review_status_reasons'),'| cr_review',crs,cr.get('review_status_details'),cr.get('review_status_reasons'),'| media',mid,mn,'| created',a.get('created_at','')[:16])
    except Exception as e: return ('ERR',repr(e))
for A in ACC:
    print('=== ACCOUNT',A)
    for c in pages(f'/adaccounts/{A}/campaigns?limit=1000','campaigns'):
        c=c['campaign']
        if not re.search('oil',c['name'],re.I): continue
        ads=[(c,x['ad']) for x in pages(f"/campaigns/{c['id']}/ads?limit=1000",'ads')]
        print('camp',c['name'],c['status'],len(ads),flush=True)
        with ThreadPoolExecutor(8) as ex:
            for r in ex.map(chk,ads):
                if r: print(*r,flush=True)
    print('done',A,flush=True)
