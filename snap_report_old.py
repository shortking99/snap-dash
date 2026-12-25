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
P = {'saroukh': r'saroukh|srkh|SA050402', 'bathroom': r'bath|SA030104CSNEW', 'table': r'table|SA05100130', 'speaker': r'speaker|spk|SA030106|SA030102'}
camps = [c['campaign'] for c in pages(f'/v1/adaccounts/{A}/campaigns?limit=1000', 'campaigns')]
print('campaigns', len(camps))
ad2 = {}  # ad id -> (product, creative, campaign name)
for c in camps:
    for p, rx in P.items():
        if re.search(rx, c['name'], re.I) and not re.search('chaffat|MUO', c['name'], re.I):
            for a in pages(f"/v1/campaigns/{c['id']}/ads?limit=1000", 'ads'):
                a = a['ad']; ad2[a['id']] = (p, a['creative_id'], c['name'])
            break
print('ads mapped', len(ad2))
tot = collections.defaultdict(lambda: [0.0, 0, set()]); rec = collections.defaultdict(lambda: [0.0, 0])
d = datetime.date(2026, 1, 1); end = datetime.date(2026, 12, 25)
while d < end:
    e = min(d + datetime.timedelta(days=28), end)
    q = urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'ad', 'fields': 'spend,conversion_purchases', 'start_time': f'{d}T00:00:00.000+03:00', 'end_time': f'{e}T00:00:00.000+03:00'})
    j = get(f'{B}/v1/adaccounts/{A}/stats?{q}')
    try: rows = j['total_stats'][0]['total_stat']['breakdown_stats']['ad']
    except Exception: rows = []
    n = 0
    for x in rows:
        if x['id'] in ad2:
            s = x['stats'].get('spend', 0) / 1e6; pu = x['stats'].get('conversion_purchases', 0); p, cr, cn = ad2[x['id']]
            t = tot[(p, cr)]; t[0] += s; t[1] += pu; t[2].add(cn[:25]); n += 1
            if e >= datetime.date(2026, 11, 25): rr = rec[(p, cr)]; rr[0] += s; rr[1] += pu
    print('window', d, e, 'rows', len(rows), 'matched', n)
    d = e
for p in P:
    print('==', p)
    for (pp, cr), t in sorted(tot.items(), key=lambda kv: -kv[1][0]):
        if pp == p and t[0] >= 2:
            rr = rec.get((pp, cr), [0, 0])
            print(f"  {cr} all ${t[0]:.0f} {t[1]}ord cpa {t[0]/t[1]:.2f}" if t[1] else f"  {cr} all ${t[0]:.0f} 0ord", f"| 30d ${rr[0]:.0f} {rr[1]}ord", f"| camps {len(t[2])}")
