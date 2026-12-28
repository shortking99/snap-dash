"""Create campaigns with new creatives from media ids. (orig: Apply a small list of approved Snap changes (pause campaign, set campaign ACTIVE, adjust ad squad bid). Prints no secrets."""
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
import time, glob
A = 'b8187878-54b5-4c21-aedd-c01bab6e6faa'
def get(url):
    try: return json.load(urllib.request.urlopen(urllib.request.Request(url, headers={'Authorization': H['Authorization']}), timeout=120))
    except urllib.error.HTTPError as e: print('GET ERR', url, e.read().decode()[:300]); return {}
def mp(fields, fname=None, fdata=None):
    bd = '----sv' + str(time.time_ns()); body = b''
    for k, v in fields.items(): body += f'--{bd}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
    if fdata is not None: body += f'--{bd}\r\nContent-Disposition: form-data; name="file"; filename="{fname}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode() + fdata + b'\r\n'
    return body + f'--{bd}--\r\n'.encode(), 'multipart/form-data; boundary=' + bd
def post(url, fields, fname=None, fdata=None, to=300):
    body, ct = mp(fields, fname, fdata)
    req = urllib.request.Request(url, method='POST', data=body, headers={'Authorization': H['Authorization'], 'Content-Type': ct})
    try: return 200, urllib.request.urlopen(req, timeout=to).read().decode()
    except urllib.error.HTTPError as e: return e.code, e.read().decode()[:500]
    except Exception as e: return 0, repr(e)
def upload(mid, name, data):
    PART = 16 * 1024 * 1024; n = (len(data) + PART - 1) // PART
    c, t = post(f'{B}/media/{mid}/multipart-upload-v2?action=INIT', {'file_name': name + '.mp4', 'file_size': len(data), 'number_of_parts': n})
    print('  INIT', c, t[:300])
    if c != 200: return c, t
    j = json.loads(t); r0 = j.get('result', j); uid = r0['upload_id']; ap = r0['add_path']; fp = r0['finalize_path']
    for k in range(n):
        c, t = post('https://adsapi.snapchat.com' + ap, {'part_number': k + 1, 'upload_id': uid}, name + '.part', data[k*PART:(k+1)*PART], 600)
        print('  ADD', k + 1, '/', n, c, t[:120])
        if c != 200: return c, t
    c, t = post('https://adsapi.snapchat.com' + fp, {'upload_id': uid}, to=300)
    print('  FINALIZE', c, t[:200]); return c, t
CREATE = r'''
specs = json.load(open(sys.argv[1]))
DROP = {'id','created_at','updated_at','delivery_status','delivery_status_details','effective_status'}
def clean(o): return {k:v for k,v in o.items() if k not in DROP and v is not None}
for s in specs:
    c, j = call('GET', f"{B}/campaigns/{s['template_campaign']}")
    tc = j['campaigns'][0]['campaign']
    c, j = call('GET', f"{B}/adsquads/{s['template_squad']}")
    ts = j['adsquads'][0]['adsquad']
    camp = clean(tc); camp['name'] = s['name']; camp['status'] = s.get('status', 'ACTIVE')
    camp.pop('daily_budget_micro', None) if not tc.get('daily_budget_micro') else None
    if s.get('campaign_id'): cid = s['campaign_id']; print('CAMPAIGN existing', cid)
    else:
        c, j = call('POST', f"{B}/adaccounts/{tc['ad_account_id']}/campaigns", {'campaigns': [camp]})
        if c != 200: print('CAMPAIGN FAIL', c, j); continue
        r0 = j['campaigns'][0]
        if r0.get('sub_request_status') != 'SUCCESS': print('CAMPAIGN FAIL', json.dumps(r0)[:800]); continue
        cid = r0['campaign']['id']; print('CAMPAIGN', cid, s['name'])
    print('  TARGETING', json.dumps(ts.get('targeting'))[:1800])
    print('  template squad keys', {k: (v if k in ('placement','placement_v2','type','optimization_goal','bid_strategy','billing_event','pixel_id','targeting') and k!='targeting' else '.') for k, v in ts.items()})
    sq = clean(ts); sq.pop('placement', None); sq['placement_v2'] = {'config': 'AUTOMATIC'}; [sq.pop(k, None) for k in ('targeting_reach_status','creation_state','delivery_properties_version','auto_bid','target_bid')]; sq['campaign_id'] = cid; sq['name'] = s['name'] + ' sq'; sq['bid_micro'] = s['bid_micro']
    sq['daily_budget_micro'] = s['daily_budget_micro']; sq['status'] = s.get('status', 'ACTIVE')
    c, j = call('POST', f"{B}/campaigns/{cid}/adsquads", {'adsquads': [sq]})
    if c != 200 or j['adsquads'][0].get('sub_request_status') != 'SUCCESS': print('SQUAD FAIL', c, json.dumps(j)[:1200]); continue
    sid = j['adsquads'][0]['adsquad']['id']; print('  SQUAD', sid, 'bid', s['bid_micro']/1e6, 'budget', s['daily_budget_micro']/1e6)
    c, j = call('GET', f"{B}/ads/{s['template_ad']}")
    ta = j['ads'][0]['ad']
    c, j = call('GET', f"{B}/ads/{s['template_ad']}")
    ta = j['ads'][0]['ad']
    c, j = call('GET', f"{B}/creatives/{ta['creative_id']}")
    tcr = j['creatives'][0]['creative']
    CDROP = DROP | {'packaging_status','semantic_id','shareable','review_status','review_status_details'}
    url0 = s.get('url') or tcr['web_view_properties']['url'].split('?')[0]
    for nm, media, *hl in s['ads']:
        cr = clean(tcr); [cr.pop(k, None) for k in CDROP]
        cr['name'] = nm; cr['top_snap_media_id'] = media; cr['brand_name'] = 'souqlak.store'
        if hl: cr['headline'] = hl[0]
        cr['web_view_properties'] = dict(cr['web_view_properties']); cr['web_view_properties']['url'] = url0 + '?utm_source=snap&utm_medium=paid&utm_campaign={{campaign.id}}&utm_term={{adSet.id}}&utm_content={{ad.id}}'
        c, j = call('POST', f"{B}/adaccounts/{tcr['ad_account_id']}/creatives", {'creatives': [cr]})
        if c != 200 or j['creatives'][0].get('sub_request_status') != 'SUCCESS': print('  CREATIVE FAIL', nm, c, json.dumps(j)[:900]); continue
        crid = j['creatives'][0]['creative']['id']
        ad = clean(ta); ad.pop('ad_squad_id', None); ad['ad_squad_id'] = sid; ad['creative_id'] = crid; ad['name'] = nm; ad['status'] = s.get('status', 'ACTIVE')
        c, j = call('POST', f"{B}/adsquads/{sid}/ads", {'ads': [ad]})
        ok = c == 200 and j['ads'][0].get('sub_request_status') == 'SUCCESS'
        print('  AD', nm, crid[:8], 'OK' if ok else ('FAIL %s %s' % (c, json.dumps(j)[:600])))

'''
import subprocess
ALL = json.load(open(sys.argv[1]))
for i, spec0 in enumerate(ALL):
    ads = []
    for nm, fn in spec0['videos']:
        data = None
        for _t in range(8):
            try: data = urllib.request.urlopen('https://raw.githubusercontent.com/shortking99/snap-dash/remix-vids/' + spec0.get('dir','vids2') + '/' + fn, timeout=300).read(); break
            except Exception as e: print('download retry', fn, e); time.sleep(15 * (_t + 1))
        if data is None: continue
        print('downloaded', fn, len(data))
        c, j = call('POST', f'{B}/adaccounts/{A}/media', {'media': [{'name': spec0['product'] + ' ' + nm + ' remix', 'type': 'VIDEO', 'ad_account_id': A}]})
        try: mid = j['media'][0]['media']['id']
        except Exception: print('MEDIA CREATE FAIL', nm, c, j); continue
        c, j = upload(mid, nm, data); print('upload', nm, mid, c, j[:150])
        st = None
        for _ in range(60):
            st = get(f'{B}/media/{mid}')['media'][0]['media']['media_status']
            if st == 'READY': break
            time.sleep(6)
        print('  status', st)
        if st == 'READY': ads.append(['remix ' + nm + ' - CLD', mid])
    if len(ads) != len(spec0['videos']): print('NOT ALL MEDIA READY for', spec0['name']); continue
    spec0['ads'] = ads
    json.dump([spec0], open(f'/tmp/spec{i}.json', 'w'))
    sys.argv[1] = f'/tmp/spec{i}.json'
    exec(compile(CREATE, 'create', 'exec'))
