"""CLD rules engine: deterministic, no LLM. DRY-RUN by default.
Applies the project's CLD rules to Snap ad account b8187878-... for campaigns whose name ends in "CLD".
  python cld_rules.py            -> dry run (prints + writes logs/, never changes the account)
  python cld_rules.py --live     -> applies pause / bid / budget changes (or env CLD_LIVE=1)
  python cld_rules.py --mock f   -> offline test with a JSON fixture (always dry-run)
Env: SNAP_CLIENT_ID, SNAP_CLIENT_SECRET, SNAP_REFRESH_TOKEN, optional SNAP_AD_ACCOUNT,
     LF_ORDERS_FILE (optional JSON {"<campaign_id>": real_orders_today} to override Snap purchases when higher)
Orders = max(Snap purchases, LF orders). Day = KSA (UTC+3)."""
import os, sys, json, datetime, urllib.request, urllib.parse, urllib.error

ACCOUNT = os.environ.get('SNAP_AD_ACCOUNT', 'b8187878-54b5-4c21-aedd-c01bab6e6faa')
TZ = datetime.timezone(datetime.timedelta(hours=3))
FX = 1e6
# product keyword (lowercase, in campaign name) -> (breakeven/cap $, lenient)
PRODUCTS = {'oil': (5.31, False), 'chaffat': (5.36, False), 'steam': (5.36, False), 'saroukh': (5.33, False),
            'doulab': (6.0, False), 'bathroom': (5.50, False), 'workout': (4.50, False), 'cake': (5.40, True),
            'dash': (6.0, True), 'gun': (6.0, True), 'table': (6.0, True)}
KILL_ZERO, KILL_CPA_SPEND = 10.0, 15.0
WARN_HOUR_SPEND, BID_STEP = 8.0, 0.50
SCALE_MIN_ORDERS, SCALE_CPA_FRAC, BID_CEIL_FRAC, BUDGET_UP = 3, 0.75, 0.80, 0.20
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs', 'state.json')

def product_of(name):
    n = name.lower()
    for k in PRODUCTS:
        if k in n: return k
    return None

# ---------- Snap API ----------
_tok = None
def token():
    global _tok
    if _tok: return _tok
    d = urllib.parse.urlencode({'grant_type': 'refresh_token', 'client_id': os.environ['SNAP_CLIENT_ID'],
        'client_secret': os.environ['SNAP_CLIENT_SECRET'], 'refresh_token': os.environ['SNAP_REFRESH_TOKEN']}).encode()
    _tok = json.load(urllib.request.urlopen('https://accounts.snapchat.com/login/oauth2/access_token', d, timeout=30))['access_token']
    return _tok
def call(method, url, body=None):
    if not url.startswith('http'): url = 'https://adsapi.snapchat.com' + url
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={'Authorization': 'Bearer ' + token(), 'Content-Type': 'application/json'})
    try: return json.load(urllib.request.urlopen(req, timeout=60))
    except urllib.error.HTTPError as e: raise RuntimeError(f'{e.code} {e.read().decode()[:500]}')
def pages(path, key):
    out, j = [], call('GET', path)
    while True:
        out += [x[key[:-1]] for x in j.get(key, [])]
        n = j.get('paging', {}).get('next_link')
        if not n: return out
        j = call('GET', n)

class Live:
    def __init__(self, now, live=False): self.now = now; self.live = live
    def campaigns(self): return pages(f'/v1/adaccounts/{ACCOUNT}/campaigns', 'campaigns')
    def squads(self): return pages(f'/v1/adaccounts/{ACCOUNT}/adsquads', 'adsquads')
    def _rng(self, a, b): return a.isoformat(timespec='milliseconds'), b.isoformat(timespec='milliseconds')
    def squad_stats(self, start, end):
        s, e = self._rng(start, end)
        j = call('GET', f'/v1/adaccounts/{ACCOUNT}/stats?' + urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'adsquad',
            'start_time': s, 'end_time': e, 'fields': 'spend,conversion_purchases'}))
        out = {}
        for x in j['total_stats'][0]['total_stat'].get('breakdown_stats', {}).get('adsquad', []):
            t = x['stats']; out[x['id']] = (t.get('spend', 0) / FX, t.get('conversion_purchases', 0))
        return out
    def today(self):
        d = datetime.datetime.combine(self.now.date(), datetime.time(), TZ)
        return self.squad_stats(d, d + datetime.timedelta(days=1))
    def last_hour(self):
        h = self.now.replace(minute=0, second=0, microsecond=0)
        return self.squad_stats(h - datetime.timedelta(hours=1), h)  # last full hour
    def put_squad(self, sq, changes):
        if not self.live: raise RuntimeError('write blocked: dry-run')
        sq = dict(sq); sq.update(changes)
        for k in ('created_at', 'updated_at', 'delivery_status', 'effective_status'): sq.pop(k, None)
        return call('PUT', f'/v1/campaigns/{sq["campaign_id"]}/adsquads', {'adsquads': [sq]})

class Mock:
    def __init__(self, f, now): self.d = json.load(open(f)); self.now = now
    def campaigns(self): return self.d['campaigns']
    def squads(self): return self.d['squads']
    def today(self): return {k: tuple(v) for k, v in self.d['today'].items()}
    def last_hour(self): return {k: tuple(v) for k, v in self.d['hour'].items()}

# ---------- rules ----------
def decide(sq, camp, prod, spent, orders, h_spent, h_orders, warned):
    """Returns (rule, action_dict or None, reason). Pure function: easy to test."""
    be, lenient = PRODUCTS[prod]
    limit = be
    cpa = spent / orders if orders else None
    bid = sq.get('bid_micro', 0) / FX
    budget = sq.get('daily_budget_micro', 0) / FX
    if orders == 0 and spent >= KILL_ZERO:
        return 'KILL', {'status': 'PAUSED'}, f'${spent:.2f} spent, 0 orders'
    if orders and spent >= KILL_CPA_SPEND and cpa > limit and not lenient:
        return 'KILL', {'status': 'PAUSED'}, f'${spent:.2f} spent, CPA ${cpa:.2f} > limit ${limit:.2f}'
    if h_spent >= WARN_HOUR_SPEND:
        h_cpa = h_spent / h_orders if h_orders else float('inf')
        if h_cpa > limit and not lenient:
            if warned: return 'WARN2', {'status': 'PAUSED'}, f'last-hour CPA ${h_cpa:.2f} still > ${limit:.2f} after bid cut'
            if bid - BID_STEP > 0: return 'WARN', {'bid_micro': int(round((bid - BID_STEP) * FX))}, f'last-hour ${h_spent:.2f}, CPA {h_cpa:.2f} > {limit:.2f}: bid {bid:.2f}->{bid-BID_STEP:.2f}'
    if orders >= SCALE_MIN_ORDERS and cpa <= SCALE_CPA_FRAC * limit:
        ch, why = {}, []
        ceil = BID_CEIL_FRAC * limit
        if bid and bid + BID_STEP <= ceil + 1e-9: ch['bid_micro'] = int(round((bid + BID_STEP) * FX)); why.append(f'bid {bid:.2f}->{bid+BID_STEP:.2f}')
        if budget: nb = round(budget * (1 + BUDGET_UP), 2); ch['daily_budget_micro'] = int(nb * FX); why.append(f'budget {budget:.2f}->{nb:.2f}')
        if ch: return 'SCALE', ch, f'{orders} orders, CPA ${cpa:.2f} <= {SCALE_CPA_FRAC*100:.0f}% of ${limit:.2f}; ' + ', '.join(why)
    return None, None, f'spent ${spent:.2f}, orders {orders}'

def main():
    live = ('--live' in sys.argv or os.environ.get('CLD_LIVE') == '1')
    mock = sys.argv[sys.argv.index('--mock') + 1] if '--mock' in sys.argv else None
    if mock: live = False
    now = datetime.datetime.now(TZ)
    src = Mock(mock, now) if mock else Live(now, live)
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    day = str(now.date())
    if state.get('day') != day: state = {'day': day, 'warned': []}
    camps = {c['id']: c for c in src.campaigns() if c['name'].strip().upper().endswith('CLD')}
    today, hour = src.today(), src.last_hour()
    lf = json.load(open(os.environ['LF_ORDERS_FILE'])) if os.environ.get('LF_ORDERS_FILE') and os.path.exists(os.environ['LF_ORDERS_FILE']) else {}
    lines = [f'== CLD rules run {now.isoformat(timespec="seconds")} mode={"LIVE" if live else "DRY-RUN"} ==']
    for sq in src.squads():
        c = camps.get(sq['campaign_id'])
        if not c or sq.get('status') != 'ACTIVE' or c.get('status') != 'ACTIVE': continue
        prod = product_of(c['name'])
        if not prod: lines.append(f'SKIP {c["name"]}: unknown product'); continue
        spent, snap_o = today.get(sq['id'], (0, 0)); hs, ho = hour.get(sq['id'], (0, 0))
        orders = max(snap_o, lf.get(c['id'], 0)) if len([s for s in src.squads() if s['campaign_id'] == c['id'] and s.get('status') == 'ACTIVE']) == 1 else snap_o
        rule, act, why = decide(sq, c, prod, spent, orders, hs, ho, sq['id'] in state['warned'])
        if not rule: lines.append(f'OK    {c["name"]}: {why}'); continue
        line = f'{rule:6}{c["name"]} [{sq["id"][:8]}]: {why} -> {json.dumps(act)}'
        if live:
            try: src.put_squad(sq, act); line += '  APPLIED'
            except Exception as e: line += f'  FAILED {e}'
            if rule == 'WARN': state['warned'].append(sq['id'])
        else: line += '  (dry-run, not applied)'
        lines.append(line)
    out = '\n'.join(lines); print(out)
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    open(os.path.join(os.path.dirname(STATE), 'actions.log'), 'a').write(out + '\n')
    if live: json.dump(state, open(STATE, 'w'))
if __name__ == '__main__':
    try: main()
    except Exception as e:  # never fail the cron noisily; a failed read changes nothing
        print('cld_rules error (no changes made):', repr(e)[:500])
