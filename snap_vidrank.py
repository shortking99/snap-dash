"""Read-only: rank doulab videos (by media id) over a date range. Prints no secrets."""
import os, sys, json, base64, urllib.request, urllib.parse, urllib.error, collections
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
def get(url, params=None):
    if params: url += '?' + urllib.parse.urlencode(params)
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=H), timeout=90))
B = 'https://adsapi.snapchat.com/v1'
A = 'b8187878-54b5-4c21-aedd-c01bab6e6faa'
S, E = sys.argv[1], sys.argv[2]   # ISO with +03:00
j = get(f'{B}/adaccounts/{A}/campaigns', {'limit': 1000}); camps = []
while True:
    camps += [x['campaign'] for x in j['campaigns']]
    n = j.get('paging', {}).get('next_link')
    if not n: break
    j = get(n)
dl = [c for c in camps if 'doulab' in c['name'].lower()]
print('doulab campaigns', len(dl))
st = get(f'{B}/adaccounts/{A}/stats', {'granularity': 'TOTAL', 'breakdown': 'ad', 'start_time': S, 'end_time': E, 'fields': 'spend,conversion_purchases,impressions,swipes'})
ads = {x['id']: x['stats'] for x in st['total_stats'][0]['total_stat']['breakdown_stats']['ad']}
cache = {}
agg = collections.defaultdict(lambda: dict(spend=0, orders=0, imp=0, swipes=0, ads=0, camps=set(), names=collections.Counter(), heads=collections.Counter(), review=collections.Counter(), active=0))
for c in dl:
    try: j = get(f"{B}/campaigns/{c['id']}/ads", {'limit': 1000})
    except Exception as e: print('ERR', c['id'][:8], e); continue
    for a in j['ads']:
        a = a['ad']; s = ads.get(a['id'], {})
        sp = s.get('spend', 0) / 1e6
        if sp == 0 and a['status'] != 'ACTIVE': continue
        cid = a['creative_id']
        if cid not in cache:
            try: cache[cid] = get(f'{B}/creatives/{cid}')['creatives'][0]['creative']
            except Exception as e: cache[cid] = {}; print('ERR cr', cid[:8])
        cr = cache[cid]; m = cr.get('top_snap_media_id', 'NA')
        g = agg[m]; g['spend'] += sp; g['orders'] += s.get('conversion_purchases', 0); g['imp'] += s.get('impressions', 0); g['swipes'] += s.get('swipes', 0)
        g['ads'] += 1; g['camps'].add(c['id'][:8]); g['names'][a['name']] += 1; g['heads'][cr.get('headline', '')] += 1; g['review'][a.get('review_status', '?')] += 1
        g['active'] += a['status'] == 'ACTIVE'; g.setdefault('creatives', set()).add(cid[:8])
rows = sorted(agg.items(), key=lambda kv: -kv[1]['orders'])
for m, g in rows:
    if g['spend'] < 5: continue
    print(json.dumps(dict(media=m, spend=round(g['spend'], 1), orders=g['orders'], cpa=round(g['spend'] / g['orders'], 2) if g['orders'] else None, imp=g['imp'], swipes=g['swipes'], ads=g['ads'], camps=len(g['camps']), creatives=sorted(g['creatives']), name=g['names'].most_common(1)[0][0], heads=g['heads'].most_common(2), review=dict(g['review']), active_ads=g['active']), ensure_ascii=False))
