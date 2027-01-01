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
import hashlib, subprocess
ids = json.load(open(sys.argv[1]))['ids']
os.makedirs('out', exist_ok=True)
for i in ids:
    m = get(f'{B}/v1/media/{i}')['media'][0]['media']
    link = m.get('download_link')
    p = f'out/{i[:8]}.mp4'
    with open(p, 'wb') as f: f.write(urllib.request.urlopen(link, timeout=300).read())
    h = hashlib.sha256(open(p,'rb').read()).hexdigest()[:16]
    d = subprocess.run(['ffprobe','-v','error','-show_entries','format=duration','-of','csv=p=0',p],capture_output=True,text=True).stdout.strip()
    print('HASH', i[:8], m.get('created_at','')[:19], m.get('name'), os.path.getsize(p), h, d, flush=True)
    for k in range(4):
        t = float(d or 10) * (k+0.5) / 4
        subprocess.run(['ffmpeg','-v','error','-y','-ss',str(t),'-i',p,'-frames:v','1','-vf','scale=240:-1',f'out/{i[:8]}_{k}.jpg'])
    os.remove(p)
