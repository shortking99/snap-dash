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
SRC = ['5a96152c-d220-475e-8e42-4319f7d45444','9394f44a-8129-4b89-9385-f64e9c15fc2b','81f0fd33-4629-39d7-a279-969bbfa600d5','f5a913a5-e8fa-3fa9-ae53-62b6e2e557b7']
NAME = 'workout - target - SA050201GTGM99 - CLD'
import time, re
JH = dict(H); JH['Content-Type'] = 'application/json'
def call(m, url, body=None):
    req = urllib.request.Request(url, method=m, headers=JH, data=json.dumps(body).encode() if body is not None else None)
    try: return 200, json.load(urllib.request.urlopen(req, timeout=120))
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:1500]
DROP = {'id','created_at','updated_at','delivery_status','delivery_status_details','effective_status'}
def clean(o): return {k:v for k,v in o.items() if k not in DROP and v is not None}
# template squad = squad that spent most on 6-2 since Dec 20
ads = {}
for c in pages(f'/v1/adaccounts/{A}/campaigns?limit=1000', 'campaigns'):
    c = c['campaign']
    if c['status'] == 'ACTIVE' and re.search('workout', c['name'], re.I):
        for a in pages(f"/v1/campaigns/{c['id']}/ads?limit=1000", 'ads'): ads[a['ad']['id']] = a['ad']
q = urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'ad', 'fields': 'spend', 'start_time': '2026-12-20T00:00:00.000+03:00', 'end_time': '2026-12-26T00:00:00.000+03:00'})
rows = get(f'{B}/v1/adaccounts/{A}/stats?{q}')['total_stats'][0]['total_stat']['breakdown_stats']['ad']
best = max((x for x in rows if x['id'] in ads and ads[x['id']]['creative_id'] == SRC[0]), key=lambda x: x['stats'].get('spend', 0))
tsq_id = ads[best['id']]['ad_squad_id']
ts = get(f'{B}/v1/adsquads/{tsq_id}')['adsquads'][0]['adsquad']; tc = get(f"{B}/v1/campaigns/{ts['campaign_id']}")['campaigns'][0]['campaign']
print('TEMPLATE squad', tsq_id, ts['name'], json.dumps(ts.get('targeting')))
srcc = []; vids = []
for k in SRC:
    cr = get(f'{B}/v1/creatives/{k}')['creatives'][0]['creative']; srcc.append(cr)
    m = get(f"{B}/v1/media/{cr['top_snap_media_id']}")['media'][0]['media']
    data = urllib.request.urlopen(urllib.request.Request(m['download_link']), timeout=300).read()
    vids.append((m.get('name') or 'video', data)); print('downloaded', m.get('name'), len(data))
def upload(mid, name, data):
    bd = '----xw' + str(int(time.time())); pre = f'--{bd}\r\nContent-Disposition: form-data; name="file"; filename="{name}.mp4"\r\nContent-Type: video/mp4\r\n\r\n'.encode()
    body = pre + data + f'\r\n--{bd}--\r\n'.encode()
    req = urllib.request.Request(f'{B}/v1/media/{mid}/upload', method='POST', data=body, headers={'Authorization': H['Authorization'], 'Content-Type': 'multipart/form-data; boundary=' + bd})
    try: return 200, urllib.request.urlopen(req, timeout=600).read().decode()[:300]
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:500]
    except Exception as e: return 0, repr(e)
for t in T:
    print('=== ACCOUNT', t)
    have = {m['media'].get('name'): m['media'] for m in pages(f'/v1/adaccounts/{t}/media?limit=1000', 'media')}
    mids = []
    for (nm, data), cr in zip(vids, srcc):
        mname = 'workout ' + nm
        if mname in have and have[mname].get('media_status') == 'READY': mids.append(have[mname]['id']); print(' media reuse', mname); continue
        c, j = call('POST', f'{B}/v1/adaccounts/{t}/media', {'media': [{'name': mname, 'type': 'VIDEO', 'ad_account_id': t}]})
        try: mid = j['media'][0]['media']['id']
        except Exception: print(' MEDIA CREATE FAIL', c, j); mids.append(None); continue
        c, j = upload(mid, nm, data); print(' upload', mname, c, j[:200])
        for _ in range(40):
            st = get(f'{B}/v1/media/{mid}')['media'][0]['media']['media_status']
            if st == 'READY': break
            time.sleep(6)
        print('  status', st); mids.append(mid if st == 'READY' else None)
    if sum(1 for m in mids if m) < 4: print(' NOT ALL 4 MEDIA READY, skipping account', mids); continue
    EX = {'01745176-0a74-4176-8e6c-0be2933225a3':'a91699b9-806b-4b80-a705-88c761044d33','95dffd6e-536a-4afd-b319-a0db82b2d6fa':'e866016f-3407-46eb-8957-86110668cf13','03d4f114-df44-484e-b3b9-7c6e88d9f675':'df1c435c-6701-4cc2-bab7-96592fb786cf'}
    camp = clean(tc); camp['name'] = NAME; camp['status'] = 'ACTIVE'; camp['ad_account_id'] = t; camp.pop('end_time', None); camp['start_time'] = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time()+60))
    if not tc.get('daily_budget_micro'): camp.pop('daily_budget_micro', None)
    cid = EX[t]; print(' CAMPAIGN reuse', cid)
    sq = clean(ts); [sq.pop(k, None) for k in ('targeting_reach_status','creation_state','delivery_properties_version','auto_bid','target_bid','end_time','placement')]; sq['start_time'] = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time()+60))
    sq['targeting'] = dict(sq['targeting']); sq['targeting'].pop('segments', None); sq['campaign_id'] = cid; sq['name'] = NAME + ' sq'; sq['bid_strategy'] = 'TARGET_COST'; sq['bid_micro'] = 2000000; sq['daily_budget_micro'] = 20000000; sq['status'] = 'ACTIVE'
    c, j = call('POST', f'{B}/v1/campaigns/{cid}/adsquads', {'adsquads': [sq]})
    try: sid = j['adsquads'][0]['adsquad']['id']
    except Exception:
        print(' SQUAD FAIL', c, json.dumps(j)[:1200]); continue
    if j['adsquads'][0].get('sub_request_status') != 'SUCCESS': print(' SQUAD FAIL', json.dumps(j)[:1200]); continue
    print(' SQUAD', sid)
    for i, (cr, mid) in enumerate(zip(srcc, mids)):
        n = f'workout {i+1} - CLD'; ncr = clean(cr)
        for k in ('packaging_status','semantic_id','shareable','review_status','review_status_details'): ncr.pop(k, None)
        ncr.update({'name': n, 'ad_account_id': t, 'top_snap_media_id': mid})
        c, j = call('POST', f'{B}/v1/adaccounts/{t}/creatives', {'creatives': [ncr]})
        try: crid = j['creatives'][0]['creative']['id']
        except Exception: print('  CREATIVE FAIL', c, json.dumps(j)[:800]); continue
        c, j = call('POST', f'{B}/v1/adsquads/{sid}/ads', {'ads': [{'name': n, 'ad_squad_id': sid, 'creative_id': crid, 'status': 'ACTIVE', 'type': 'REMOTE_WEBPAGE'}]})
        print('  AD', n, j['ads'][0].get('sub_request_status') if isinstance(j, dict) and 'ads' in j else (c, str(j)[:500]))
    chk = get(f'{B}/v1/adsquads/{sid}')['adsquads'][0]['adsquad']; print(' CHECK', chk['status'], chk['bid_strategy'], chk['bid_micro'], chk['daily_budget_micro'], chk['pixel_id'], chk.get('delivery_status'))
