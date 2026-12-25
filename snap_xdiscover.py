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
import re, datetime
def show(label, x): print(label, json.dumps(x)[:1500])
acc = get(f'{B}/v1/adaccounts/{A}')
a0 = acc['adaccounts'][0]['adaccount']; show('CLD acct', {k: a0.get(k) for k in ('name','status','currency','timezone','organization_id','funding_source_ids','advertiser','regulations')})
org = a0.get('organization_id')
for t in T:
    j = get(f'{B}/v1/adaccounts/{t}')
    try:
        x = j['adaccounts'][0]['adaccount']; show('TEST acct', {k: x.get(k) for k in ('id','name','status','currency','timezone','organization_id','funding_source_ids','advertiser')})
    except Exception: show('TEST acct ERR', j)
    show('  pixels', get(f'{B}/v1/adaccounts/{t}/pixels'))
    m = pages(f'/v1/adaccounts/{t}/media?limit=50', 'media'); print('  media', len(m))
    show('  fundingsources', get(f'{B}/v1/adaccounts/{t}/fundingsources'))
show('CLD pixels', get(f'{B}/v1/adaccounts/{A}/pixels'))
show('org pixels', get(f'{B}/v1/organizations/{org}/pixels'))
camps = [c['campaign'] for c in pages(f'/v1/adaccounts/{A}/campaigns?limit=1000', 'campaigns')]
wk = [c for c in camps if re.search('workout|SA050201', c['name'], re.I)]
print('workout campaigns', len(wk))
ad2 = {}
for c in wk:
    for a in pages(f"/v1/campaigns/{c['id']}/ads?limit=1000", 'ads'):
        a = a['ad']; ad2[a['id']] = (a['creative_id'], a['name'], c['name'], c['id'], a['ad_squad_id'])
tot = collections.defaultdict(lambda: [0.0, 0]); rec = collections.defaultdict(lambda: [0.0, 0])
d = datetime.date(2026, 11, 1); end = datetime.date(2026, 12, 26)
while d < end:
    e = min(d + datetime.timedelta(days=28), end)
    q = urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'ad', 'fields': 'spend,conversion_purchases', 'start_time': f'{d}T00:00:00.000+03:00', 'end_time': f'{e}T00:00:00.000+03:00'})
    j = get(f'{B}/v1/adaccounts/{A}/stats?{q}')
    try: rows = j['total_stats'][0]['total_stat']['breakdown_stats']['ad']
    except Exception: rows = []
    for x in rows:
        if x['id'] in ad2:
            k = ad2[x['id']][0]; t = tot[k]; t[0] += x['stats'].get('spend', 0) / 1e6; t[1] += x['stats'].get('conversion_purchases', 0)
    d = e
print('--- workout creatives ranked')
for k, t in sorted(tot.items(), key=lambda kv: (-kv[1][1], kv[1][0]))[:15]:
    names = {v[1] for v in ad2.values() if v[0] == k}
    print(k, f"${t[0]:.1f}", t[1], 'ord', f"cpa {t[0]/t[1]:.2f}" if t[1] else '', sorted(names)[:2])
for k, t in sorted(tot.items(), key=lambda kv: (-kv[1][1], kv[1][0]))[:6]:
    c0 = get(f'{B}/v1/creatives/{k}')['creatives'][0]['creative']
    print('CR', k, json.dumps({x: c0.get(x) for x in ('name','headline','brand_name','call_to_action','top_snap_media_id','type','ad_product','web_view_properties')})[:700])
    mid = c0.get('top_snap_media_id'); mm = get(f'{B}/v1/media/{mid}')
    print('  MEDIA', json.dumps(mm)[:600])
sq = collections.Counter(v[4] for v in ad2.values())
for sid, _ in sq.most_common(3):
    s0 = get(f'{B}/v1/adsquads/{sid}')['adsquads'][0]['adsquad']
    show('SQUAD ' + sid, {k: s0.get(k) for k in ('name','status','type','optimization_goal','bid_strategy','bid_micro','billing_event','pixel_id','conversion_window','placement_v2','placement','daily_budget_micro','child_ad_type','targeting','pacing_type','delivery_constraint')})
