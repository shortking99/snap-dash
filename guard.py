"""Loss guard: runs by itself in GitHub Actions, no AI. Reads the 4 Snap accounts, applies guard_rules.py to today's numbers.
It can only pause a campaign, lower a bid, or switch back on a campaign it paused itself. It never raises, creates or edits anything else.
mode "dry" (guard_config.json) writes down what it would do and changes nothing.
This repo and its run logs are public: logs carry only short ids and rule names. The numbers go, encrypted, to the guard-state branch."""
import os, sys, json, base64, datetime, time, urllib.request, urllib.parse, urllib.error
from concurrent.futures import ThreadPoolExecutor
import guard_rules as G

TZ = datetime.timezone(datetime.timedelta(hours=3))
SNAP = 'https://adsapi.snapchat.com'
EPOCH = datetime.datetime(1970, 1, 1, tzinfo=TZ)
hour_of = lambda t: int((t - EPOCH).total_seconds() // 3600)
parse = lambda t: datetime.datetime.fromisoformat(t.replace('Z', '+00:00')).astimezone(TZ)
iso = lambda t: t.isoformat(timespec='milliseconds')

# ---------- encryption (same scheme as build.py) ----------
def _aes(salt):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    return AESGCM(PBKDF2HMAC(hashes.SHA256(), 32, salt, 100000).derive(os.environ['DASH_KEY'].encode()))
def seal(b):
    salt, iv = os.urandom(16), os.urandom(12); return base64.b64encode(salt + iv + _aes(salt).encrypt(iv, b, None)).decode()
def unseal(t):
    raw = base64.b64decode(t); return _aes(raw[:16]).decrypt(raw[16:28], raw[28:], None)

def add_late_orders(hours, today, day_h, now_h):
    """Snap's reports are not refreshed together: sometimes one already has an order the other lacks.
    Trust the higher count, and book the extra orders on the current hour."""
    for cid, (_, orders) in today.items():
        h = hours.get(cid, {}); extra = orders - G.total(h, day_h, now_h + 1)[1]
        if h and extra > 0: s, o = h.get(now_h, (0, 0)); h[now_h] = (s, o + extra)

# ---------- Snap ----------
class Snap:
    def __init__(self):
        cid = os.environ.get('SNAP_CLIENT_ID') or '3d0daea9-147a-431e-9fe1-c687fbbe48db'
        rt = os.environ.get('SNAP_REFRESH_TOKEN') or unseal(open('token.enc').read()).decode()
        form = urllib.parse.urlencode({'grant_type': 'refresh_token', 'client_id': cid, 'client_secret': os.environ['SNAP_CLIENT_SECRET'], 'refresh_token': rt}).encode()
        for wait in (10, 20, 40, 60, 0):  # Snap limits how often one can sign in; the dashboard uses the same sign-in
            try: tok = json.load(urllib.request.urlopen('https://accounts.snapchat.com/login/oauth2/access_token', form, timeout=30))['access_token']; break
            except urllib.error.HTTPError as e:
                if not wait or e.code not in (429, 500, 502, 503, 504): raise
            except (urllib.error.URLError, TimeoutError):
                if not wait: raise
            print('sign-in busy, trying again'); time.sleep(wait)
        self.h = {'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'}
    def call(self, method, url, body=None):
        data = json.dumps(body).encode() if body is not None else None
        for i in range(4):
            try: return json.load(urllib.request.urlopen(urllib.request.Request(url, method=method, headers=self.h, data=data), timeout=90))
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504) or i == 3: raise RuntimeError(f'Snap {method} {e.code} {e.read().decode()[:200]}')
            except (urllib.error.URLError, TimeoutError) as e:
                if i == 3: raise RuntimeError(f'Snap {method} {e}')
            time.sleep(2 ** i)
    def pages(self, path, key):
        out, url = [], SNAP + path
        while url:
            j = self.call('GET', url); out += [x[key[:-1]] for x in j.get(key, [])]; url = j.get('paging', {}).get('next_link')
        return out
    def account(self, acc, day0, now, days):
        """Campaigns, and their spend and orders per hour, from yesterday 00:00 KSA until now; and totals of the `days` days before today."""
        camps = {c['id']: c for c in self.pages(f'/v1/adaccounts/{acc}/campaigns?limit=1000', 'campaigns')}
        end = now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1)
        q = urllib.parse.urlencode({'granularity': 'HOUR', 'breakdown': 'campaign', 'start_time': iso(day0 - datetime.timedelta(days=1)), 'end_time': iso(end), 'fields': 'spend,conversion_purchases'})
        j = self.call('GET', f'{SNAP}/v1/adaccounts/{acc}/stats?{q}')
        t = j['timeseries_stats'][0]
        if t.get('sub_request_status') != 'SUCCESS': raise RuntimeError('stats not ready')
        hours = {}
        for c in t['timeseries_stat'].get('breakdown_stats', {}).get('campaign', []):
            for x in c.get('timeseries', []):
                s, o = x['stats'].get('spend', 0) / 1e6, x['stats'].get('conversion_purchases', 0)
                if s or o: hours.setdefault(c['id'], {})[hour_of(parse(x['start_time']))] = (s, o)
        def totals(a, b):
            q = urllib.parse.urlencode({'granularity': 'TOTAL', 'breakdown': 'campaign', 'start_time': iso(a), 'end_time': iso(b), 'fields': 'spend,conversion_purchases'})
            t = self.call('GET', f'{SNAP}/v1/adaccounts/{acc}/stats?{q}')['total_stats'][0]
            if t.get('sub_request_status') != 'SUCCESS': raise RuntimeError('totals not ready')
            return {c['id']: (c['stats'].get('spend', 0) / 1e6, c['stats'].get('conversion_purchases', 0)) for c in t['total_stat'].get('breakdown_stats', {}).get('campaign', [])}
        add_late_orders(hours, totals(day0, end), hour_of(day0), hour_of(now))
        past = totals(day0 - datetime.timedelta(days=days), day0)
        return camps, hours, past
    def today(self, cid, day0, now):
        """One campaign's day total asked by itself: the report that shows new orders first."""
        q = lambda end: urllib.parse.urlencode({'granularity': 'TOTAL', 'start_time': iso(day0), 'end_time': iso(end), 'fields': 'spend,conversion_purchases'})
        z = self.call('GET', f'{SNAP}/v1/campaigns/{cid}/stats?{q(now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1))}')['total_stats'][0]['total_stat']['stats']
        q = q(day0 + datetime.timedelta(days=1)); w = self.call('GET', f'{SNAP}/v1/campaigns/{cid}/stats?{q}')['total_stats'][0]['total_stat']['stats']
        print('compare', cid[:8], 'to this hour', z.get('conversion_purchases'), 'whole day', w.get('conversion_purchases'))
        t = self.call('GET', f'{SNAP}/v1/campaigns/{cid}/stats?{q}')['total_stats'][0]
        if t.get('sub_request_status') != 'SUCCESS': raise RuntimeError('campaign total not ready')
        return t['total_stat']['stats'].get('spend', 0) / 1e6, t['total_stat']['stats'].get('conversion_purchases', 0)
    def squads(self, cid):
        return [s for s in self.pages(f'/v1/campaigns/{cid}/adsquads', 'adsquads') if s.get('status') == 'ACTIVE']
    def get_campaign(self, cid): return self.call('GET', f'{SNAP}/v1/campaigns/{cid}')['campaigns'][0]['campaign']
    def set_status(self, cid, want, expect):
        """Reads the campaign again just before writing, and once after. Returns True only if Snap shows the new status."""
        c = self.get_campaign(cid)
        if c['status'] != expect: return False
        c['status'] = want
        r = self.call('PUT', f"{SNAP}/v1/adaccounts/{c['ad_account_id']}/campaigns", {'campaigns': [c]})
        if r['campaigns'][0].get('sub_request_status') != 'SUCCESS': raise RuntimeError('Snap refused the change')
        return self.get_campaign(cid)['status'] == want
    def set_bids(self, cid, squads, step, floor):
        done = []
        for s in squads:
            old = s['bid_micro']; new = max(int(old - step * 1e6), int(floor * 1e6))
            if new >= old: continue
            s = dict(s, bid_micro=new)
            r = self.call('PUT', f'{SNAP}/v1/campaigns/{cid}/adsquads', {'adsquads': [s]})
            if r['adsquads'][0].get('sub_request_status') != 'SUCCESS': raise RuntimeError('Snap refused the bid')
            done.append(f'{old / 1e6:.2f}->{new / 1e6:.2f}')
        return done

# ---------- memory between runs: one encrypted file on the guard-state branch ----------
class Store:
    def __init__(self):
        self.url = f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/contents/guard.enc"
        self.h = {'Authorization': 'Bearer ' + os.environ['GITHUB_TOKEN'], 'Accept': 'application/vnd.github+json'}; self.sha = None
    def load(self):
        try: j = json.load(urllib.request.urlopen(urllib.request.Request(self.url + '?ref=guard-state', headers=self.h), timeout=30))
        except urllib.error.HTTPError as e:
            if e.code == 404: return {}
            raise
        self.sha = j['sha']; return json.loads(unseal(base64.b64decode(j['content']).decode()))
    def save(self, st):
        body = {'message': 'guard state', 'branch': 'guard-state', 'content': base64.b64encode(seal(json.dumps(st, ensure_ascii=False).encode()).encode()).decode()}
        if self.sha: body['sha'] = self.sha
        j = json.load(urllib.request.urlopen(urllib.request.Request(self.url, method='PUT', headers=self.h, data=json.dumps(body).encode()), timeout=30))
        self.sha = j['content']['sha']

def sheet_from_log(log, day, mode):
    """Today's memory per campaign, rebuilt from the log, so that a freeze in the middle of the day does not forget a bid cut or a pause."""
    camps = {}
    for x in log:
        if x['mode'] != mode or not x['ok'] or x['t'][:10] != day: continue
        m = camps.setdefault(x['id'], {})
        if x['act'] == 'pause': m.update(off=x['rule'], at=x['t'])
        elif x['act'] == 'revive': m.update(off=None, revived=True, at=x['t'])
        elif x['act'] in ('cut', 'watch'): m['cut'] = hour_of(parse(x['t']))
    return camps

# ---------- one check ----------
def run(cfg, snap, store, now):
    r = cfg['rules']
    frozen = cfg.get('freeze_until') and now < parse(cfg['freeze_until'])
    live = cfg['mode'] == 'live' and not frozen
    st = store.load(); day = str(now.date())
    mode = 'live' if live else 'dry'
    log = st.setdefault('log', []); did = []
    # Dry and live keep separate sheets: "would have paused" must not count as paused.
    if st.get('day') != day or st.get('mode') != mode: st.update(day=day, mode=mode, camps=sheet_from_log(log, day, mode), spent={})
    def note(cid, name, rule, act, why, ok=True):
        log.append({'t': now.isoformat(timespec='minutes'), 'id': cid, 'n': name, 'rule': rule, 'act': act, 'why': why, 'mode': mode, 'ok': ok})
        did.append(act); print(f'{mode} {act:7}{rule:8}{cid[:8]}{"" if ok else "  NOT CONFIRMED"}')
    day0 = datetime.datetime.combine(now.date(), datetime.time(), TZ); day_h, now_h = hour_of(day0), hour_of(now)
    camps, hours, past, failed = {}, {}, {}, []
    def read(acc):
        try: return acc, snap.account(acc, day0, now, r['winner_days']), None
        except Exception as e: return acc, None, e
    with ThreadPoolExecutor(4) as ex:
        for acc, res, err in ex.map(read, cfg['accounts']):
            if err: failed.append(cfg['accounts'][acc]); print('could not read', cfg['accounts'][acc], str(err)[:160]); continue
            sp = sum(s for h in res[1].values() for k, (s, o) in h.items() if k >= day_h)
            if sp < st['spent'].get(acc, 0) - 0.5: failed.append(cfg['accounts'][acc]); print('old numbers from', cfg['accounts'][acc], '- skipped'); continue
            st['spent'][acc] = sp; camps.update(res[0]); hours.update(res[1]); past.update(res[2])
    spent, orders = (sum(x) for x in zip(*[G.total(h, day_h, now_h + 1) for h in hours.values()])) if hours else (0, 0)
    down = G.tracking_down(hours.values(), now_h, r)
    if down and not st.get('down'): note('-' * 8, 'All accounts', 'outage', 'alert', 'Money is being spent but no order arrived anywhere: check the store and the pixel. Nothing is paused.')
    st['down'] = down
    skip = tuple(cfg.get('never_touch') or [])
    todo = []
    for cid, h in hours.items():
        c = camps.get(cid)
        if not c or (skip and cid.startswith(skip)): continue
        m = st['camps'].setdefault(cid, {}); p = cfg['products'][G.product_of(c['name'], cfg['products'])]; name = c['name'].strip()
        # Switched on by a person during these two days: count from that moment, so their choice gets a fair new chance.
        touched = parse(c['updated_at']); mine = m.get('at') and touched <= parse(m['at']) + datetime.timedelta(minutes=2)
        since = m.get('since', 0) if (mine and live) else hour_of(touched)
        if hour_of(touched) < min(h): since = 0
        if m.get('off'):
            print('off', cid[:8], m['off'], 'untouched' if mine else 'changed by someone', touched.strftime('%H:%M'), parse(m['at']).strftime('%H:%M'), 'since', since - day_h, m.get('since', 0) - day_h)
            person_on = live and c['status'] == 'ACTIVE'
            if person_on: st['camps'][cid] = m = {}
            else:
                if m['off'] not in ('zero', 'one', 'cpa', 'carry') or m.get('revived') or now.hour >= r['revive_before_hour'] or not (mine or not live) or down: continue
                try: add_late_orders({cid: h}, {cid: snap.today(cid, day0, now)}, day_h, now_h)
                except Exception as e: print('late orders not read', cid[:8], str(e)[:100])
                ok, s, o = G.can_revive(h, day_h, m.get('since', 0), now_h, p)
                print('revive?', cid[:8], ok, o)
                if ok:
                    try: good = snap.set_status(cid, 'ACTIVE', 'PAUSED') if live else True
                    except Exception as e: print('could not switch back on', cid[:8], str(e)[:100]); good = False
                    note(cid, name, 'late', 'revive', f'late orders: {o} orders, CPA {G.money(s / o)}', good)
                    if good: m.update(off=None, revived=True, at=datetime.datetime.now(TZ).isoformat())
                continue
        if c['status'] != 'ACTIVE' or not G.total(h, day_h, now_h + 1)[0]: continue
        judge = lambda: G.decide(h, now_h, day_h, since, p, r, m.get('cut'), G.is_winner(past.get(cid, (0, 0)), p, r))
        rule, act, why = judge()
        if act:  # before touching it, look once more for orders that have just come in
            try: add_late_orders({cid: h}, {cid: snap.today(cid, day0, now)}, day_h, now_h)
            except Exception as e: print('not confirmed, left alone', cid[:8], str(e)[:100]); continue
            rule, act, why = judge()
        if act: todo.append((cid, name, m, since, rule, act, why, G.total(h, day_h, now_h + 1), p))
    todo.sort(key=lambda x: x[7][1] * x[8]['breakeven'] - x[7][0])  # biggest loss first
    pauses = 0
    for cid, name, m, since, rule, act, why, _, p in todo:
        if down: break
        try:
            if act == 'cut':
                sq = [s for s in snap.squads(cid) if s.get('bid_micro')]
                if sq and len(sq) <= r['max_squads_for_cut']:
                    if live: bids = snap.set_bids(cid, sq, r['bid_cut'], r['bid_floor'])
                    else: bids = [f"{s['bid_micro'] / 1e6:.2f}->{max(s['bid_micro'] / 1e6 - r['bid_cut'], r['bid_floor']):.2f}" for s in sq]
                    note(cid, name, rule, 'cut', why + '; bid ' + ', '.join(bids or ['already at the lowest']))
                else: note(cid, name, rule, 'watch', why + '; too many ad sets to cut, next step is pause')
                m['cut'] = now_h
            else:
                if pauses >= r['max_pauses_per_run']: print('more to pause, next run'); break
                pauses += 1
                good = snap.set_status(cid, 'PAUSED', 'ACTIVE') if live else True
                note(cid, name, rule, 'pause', why, good)
                if good: m.update(off=rule, since=since, at=datetime.datetime.now(TZ).isoformat())
        except Exception as e: note(cid, name, rule, act, f'{why}; failed: {str(e)[:120]}', False)
    st['log'] = [x for x in log if x['t'] >= (now - datetime.timedelta(days=7)).isoformat()][-400:]
    st['fails'] = st.get('fails', 0) + 1 if failed else 0
    st['last'] = {'t': now.isoformat(timespec='seconds'), 'mode': mode, 'frozen': bool(frozen), 'spend': round(spent, 2), 'orders': orders, 'failed': failed, 'down': down,
                  'high': bool(spent >= 100 and spent > r['account_cpa'] * orders)}
    store.save(st)
    print(f'done, mode {mode}, {len(cfg["accounts"]) - len(failed)} of {len(cfg["accounts"])} accounts, {len(did)} actions')
    # GitHub emails the owner when a run fails, so fail loudly only when it is not a passing hiccup.
    if len(failed) == len(cfg['accounts']) or st['fails'] >= 3: return 1
    return 0

if __name__ == '__main__':
    cfg = json.load(open('guard_config.json'))
    if cfg['mode'] not in ('dry', 'live'): print('guard is off'); sys.exit(0)
    now = datetime.datetime.now(TZ); store = Store()
    sys.exit(run(cfg, Snap(), store, now))
