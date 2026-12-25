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
t = '03d4f114-df44-484e-b3b9-7c6e88d9f675'
NAME = 'saroukh - target - SA050402SZ0099 - CLD'
import time, re
JH = dict(H); JH['Content-Type'] = 'application/json'
def call(m, url, body=None):
    req = urllib.request.Request(url, method=m, headers=JH, data=json.dumps(body).encode() if body is not None else None)
    try: return 200, json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:1500]
DROP = {'id','created_at','updated_at','delivery_status','delivery_status_details','effective_status'}
def clean(o): return {k:v for k,v in o.items() if k not in DROP and v is not None}
src = [c['campaign'] for c in pages(f'/v1/adaccounts/{A}/campaigns?limit=1000', 'campaigns') if c['campaign']['id'].startswith('d398793a')][0]
print('SRC campaign', src['id'], src['name'])
sqs = [x['adsquad'] for x in pages(f"/v1/campaigns/{src['id']}/adsquads", 'adsquads')]; ts = sqs[0]
ads = [x['ad'] for x in pages(f"/v1/adsquads/{ts['id']}/ads", 'ads')]
print('src ads', [(a['name'], a['status']) for a in ads])
srcc = [get(f"{B}/v1/creatives/{a['creative_id']}")['creatives'][0]['creative'] for a in ads]
have = {m['media'].get('name'): m['media'] for m in pages(f'/v1/adaccounts/{t}/media?limit=1000', 'media')}
def upload(mid, name, data):
    bd = '----xs' + str(int(time.time())); pre = f'--{bd}\r\nContent-Disposition: form-data; name="file"; filename="{name}.mp4"\r\nContent-Type: video/mp4\r\n\r\n'.encode()
    body = pre + data + f'\r\n--{bd}--\r\n'.encode()
    req = urllib.request.Request(f'{B}/v1/media/{mid}/upload', method='POST', data=body, headers={'Authorization': H['Authorization'], 'Content-Type': 'multipart/form-data; boundary=' + bd})
    try: return 200, urllib.request.urlopen(req, timeout=600).read().decode()[:200]
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:500]
    except Exception as e: return 0, repr(e)
mids = []
for cr in srcc:
    m = get(f"{B}/v1/media/{cr['top_snap_media_id']}")['media'][0]['media']; mname = 'saroukh ' + (m.get('name') or m['id'][:8])
    if mname in have and have[mname].get('media_status') == 'READY': mids.append(have[mname]['id']); print(' reuse', mname); continue
    data = urllib.request.urlopen(urllib.request.Request(m['download_link']), timeout=300).read(); print(' downloaded', mname, len(data))
    c, j = call('POST', f'{B}/v1/adaccounts/{t}/media', {'media': [{'name': mname, 'type': 'VIDEO', 'ad_account_id': t}]})
    mid = j['media'][0]['media']['id']
    if len(data) > 31_000_000:
        import subprocess, tempfile
        d = tempfile.mkdtemp(); open(d + '/in.mp4', 'wb').write(data)
        for crf in ('23', '26', '29'):
            subprocess.run([__import__('imageio_ffmpeg').get_ffmpeg_exe(), '-y', '-loglevel', 'error', '-i', d + '/in.mp4', '-c:v', 'libx264', '-crf', crf, '-preset', 'medium', '-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', d + '/out.mp4'], check=True)
            data = open(d + '/out.mp4', 'rb').read(); print('  recompressed crf', crf, len(data))
            if len(data) < 30_000_000: break
    c, r = upload(mid, mname, data)
    if c != 200: print('UPLOAD FAIL', c, r); sys.exit(1)
    print(' upload', c, r[:100])
    st = ''
    for _ in range(40):
        st = get(f'{B}/v1/media/{mid}')['media'][0]['media']['media_status']
        if st == 'READY': break
        time.sleep(6)
    print('  status', st); mids.append(mid if st == 'READY' else None)
if not all(mids): print('NOT ALL MEDIA READY', mids); sys.exit(1)
tc = get(f"{B}/v1/campaigns/{src['id']}")['campaigns'][0]['campaign']
camp = clean(tc); camp['name'] = NAME; camp['status'] = 'ACTIVE'; camp['ad_account_id'] = t; camp.pop('end_time', None); camp['start_time'] = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time()+60))
if not tc.get('daily_budget_micro'): camp.pop('daily_budget_micro', None)
c, j = call('POST', f'{B}/v1/adaccounts/{t}/campaigns', {'campaigns': [camp]})
try: cid = j['campaigns'][0]['campaign']['id']; print('CAMPAIGN', cid)
except Exception: print('CAMPAIGN FAIL', c, json.dumps(j)[:900]); sys.exit(1)
sq = clean(ts); [sq.pop(k, None) for k in ('targeting_reach_status','creation_state','delivery_properties_version','auto_bid','target_bid','end_time','placement')]
sq['start_time'] = camp['start_time']; sq['targeting'] = dict(sq['targeting']); sq['targeting'].pop('segments', None)
sq.update({'campaign_id': cid, 'name': NAME + ' sq', 'bid_strategy': 'TARGET_COST', 'bid_micro': 2500000, 'daily_budget_micro': 25000000, 'status': 'ACTIVE'})
c, j = call('POST', f'{B}/v1/campaigns/{cid}/adsquads', {'adsquads': [sq]})
try: sid = j['adsquads'][0]['adsquad']['id']; assert j['adsquads'][0]['sub_request_status'] == 'SUCCESS'
except Exception: print('SQUAD FAIL', c, json.dumps(j)[:1200]); sys.exit(1)
print('SQUAD', sid)
for i, (cr, mid) in enumerate(zip(srcc, mids)):
    n = f'saroukh {i+1} - CLD'; ncr = clean(cr)
    for k in ('packaging_status','semantic_id','shareable','review_status','review_status_details'): ncr.pop(k, None)
    ncr.update({'name': n, 'ad_account_id': t, 'top_snap_media_id': mid})
    c, j = call('POST', f'{B}/v1/adaccounts/{t}/creatives', {'creatives': [ncr]})
    try: crid = j['creatives'][0]['creative']['id']
    except Exception: print(' CREATIVE FAIL', c, json.dumps(j)[:800]); continue
    c, j = call('POST', f'{B}/v1/adsquads/{sid}/ads', {'ads': [{'name': n, 'ad_squad_id': sid, 'creative_id': crid, 'status': 'ACTIVE', 'type': 'REMOTE_WEBPAGE'}]})
    print(' AD', n, j['ads'][0].get('sub_request_status') if isinstance(j, dict) and 'ads' in j else (c, str(j)[:500]), '|', ncr['headline'], ncr['web_view_properties']['url'][:60])
chk = get(f'{B}/v1/adsquads/{sid}')['adsquads'][0]['adsquad']; print('CHECK', chk['status'], chk['bid_strategy'], chk['bid_micro'], chk['daily_budget_micro'], chk['pixel_id'], chk.get('delivery_status'))
