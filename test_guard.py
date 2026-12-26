import copy, datetime, json, os, unittest, io, contextlib
import guard, guard_rules as G
CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'guard_config.json')))
R, P = CFG['rules'], CFG['products']
NOW = datetime.datetime(2026, 12, 26, 14, 20, tzinfo=guard.TZ); H = guard.hour_of(NOW); D = H - 14
MAIN = list(CFG['accounts'])[0]

class FakeSnap:
    def __init__(self, camps, hours, bid=4.0, broken=()):
        self.c, self.hrs, self.bid, self.broken, self.writes = camps, hours, bid, broken, []
    def account(self, acc, day0, now):
        if acc in self.broken: raise RuntimeError('503')
        return (copy.deepcopy(self.c), self.hrs) if acc == MAIN else ({}, {})
    def squads(self, cid): return [{'id': 's', 'bid_micro': int(self.bid * 1e6)}]
    def set_status(self, cid, want, expect):
        if self.c[cid]['status'] != expect: return False
        self.c[cid].update(status=want, updated_at=datetime.datetime.now(guard.TZ).isoformat()); self.writes.append((cid, want)); return True
    def set_bids(self, cid, sq, step, floor): self.writes.append((cid, 'bid')); return ['4.00->3.50']
class FakeStore:
    def __init__(self): self.s = {}
    def load(self): return json.loads(json.dumps(self.s))
    def save(self, s): self.s = json.loads(json.dumps(s))
def camp(name='steam x', status='ACTIVE', at='2026-12-20T00:00:00+03:00'): return {'name': name, 'status': status, 'updated_at': at}
def go(snap, store, mode='live', now=NOW, **kw):
    with contextlib.redirect_stdout(io.StringIO()): return guard.run(dict(CFG, mode=mode, freeze_until='', **kw), snap, store, now)
GOOD = {H - 1: (5, 2)}  # a healthy campaign, so that the tracking check stays quiet

class Rules(unittest.TestCase):
    def d(self, hours, prod='steam', since=0, cut=None): return G.decide(hours, H, D, since, P[prod], R, cut)[:2]
    def test_zero(self):
        self.assertEqual(self.d({H - 1: (9.9, 0)}), (None, None)); self.assertEqual(self.d({H - 1: (9, 0), H: (1, 0)}), ('zero', 'pause'))
    def test_cpa_per_product(self):
        h = {H - 5: (18, 3)}; self.assertEqual(self.d(h, 'steam')[1], 'pause'); self.assertIsNone(self.d(h, 'doulab')[1])
        self.assertIsNone(self.d({H - 5: (14.9, 1)})[1])
    def test_fresh_spend_not_judged_from_3_orders(self): self.assertIsNone(self.d({H - 5: (16, 3), H: (6, 0)})[1])
    def test_carry(self):
        self.assertEqual(self.d({D - 3: (6, 0), H - 1: (5, 0)}), ('carry', 'pause')); self.assertIsNone(self.d({D - 3: (6, 1), H - 1: (5, 0)})[1])
    def test_cold_then_pause(self):
        h = {H - 9: (20, 12), H - 2: (16, 1)}; self.assertEqual(self.d(h), ('cold', 'cut')); self.assertIsNone(self.d(h, cut=H - 1)[1])
        self.assertEqual(self.d({H - 9: (20, 12), H - 6: (16, 1), H - 2: (9, 0)}, cut=H - 4), ('cold2', 'pause'))
    def test_person_switched_on(self): self.assertIsNone(self.d({H - 6: (15, 0), H - 1: (4, 0)}, since=H - 2)[1])
    def test_products(self):
        for n, k in {'remix 2 - oil - target - SA040501FPTO0099 - CLD': 'oil', 'layer - new vids - CLD': 'other', 'high bd - workout clone - target - SA050201GTGM99 - CLD': 'workout', 'saroukh - new vids': 'saroukh', 'chaffat - x': 'chaffat'}.items():
            self.assertEqual(G.product_of(n, P), k)
class Runs(unittest.TestCase):
    def test_dry_never_writes_and_logs_once(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 1: (12, 0)}, 'g': GOOD}), FakeStore()
        go(s, m, 'dry'); go(s, m, 'dry'); self.assertEqual(s.writes, []); self.assertEqual([x['act'] for x in m.s['log']], ['pause'])
    def test_pause_then_revive_once(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 1: (12, 0)}, 'g': GOOD}), FakeStore()
        go(s, m); self.assertEqual(s.writes, [('a', 'PAUSED')])
        s.hrs['a'][H] = (0, 3); go(s, m); self.assertEqual(s.writes[-1], ('a', 'ACTIVE'))
        s.hrs['a'][H] = (20, 3); go(s, m, now=NOW + datetime.timedelta(hours=1)); self.assertEqual(s.writes[-1], ('a', 'PAUSED'))
        s.hrs['a'][H] = (20, 30); go(s, m, now=NOW + datetime.timedelta(hours=1)); self.assertEqual(len(s.writes), 3)
    def test_leaves_what_a_person_paused(self):
        s, m = FakeSnap({'a': camp(status='PAUSED'), 'g': camp()}, {'a': {H - 1: (12, 6)}, 'g': GOOD}), FakeStore(); go(s, m); self.assertEqual(s.writes, [])
    def test_person_switches_it_back_on(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 3: (12, 0)}, 'g': GOOD}), FakeStore(); go(s, m)
        s.c['a'].update(status='ACTIVE', updated_at=(NOW + datetime.timedelta(minutes=5)).isoformat()); st = m.s['camps']['a']; st['at'] = NOW.isoformat()
        go(s, m, now=NOW + datetime.timedelta(minutes=30)); self.assertEqual(len(s.writes), 1)
        s.hrs['a'][H + 1] = (10.5, 0); go(s, m, now=NOW + datetime.timedelta(hours=1)); self.assertEqual(len(s.writes), 2)
    def test_outage_pauses_nothing(self):
        s, m = FakeSnap({'a': camp(), 'b': camp()}, {'a': {H - 1: (30, 0)}, 'b': {H - 1: (30, 0)}}), FakeStore(); go(s, m)
        self.assertEqual(s.writes, []); self.assertEqual(m.s['log'][0]['act'], 'alert')
    def test_unreadable_account(self):
        s, m = FakeSnap({'a': camp()}, {'a': {H - 1: (12, 0)}}, broken=(MAIN,)), FakeStore()
        self.assertEqual([go(s, m), go(s, m), go(s, m)], [0, 0, 1]); self.assertEqual(s.writes, [])
    def test_freeze_and_never_touch(self):
        hrs = {'a': {H - 1: (12, 0)}, 'g': GOOD}; s = FakeSnap({'a': camp(), 'g': camp()}, hrs)
        with contextlib.redirect_stdout(io.StringIO()): guard.run(dict(CFG, mode='live', freeze_until='2026-12-27T00:00:00+00:00'), s, FakeStore(), NOW)
        go(s, FakeStore(), never_touch=['a']); self.assertEqual(s.writes, [])
    def test_dry_marks_do_not_leak_into_live(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 1: (12, 0)}, 'g': GOOD}), FakeStore(); go(s, m, 'dry'); go(s, m, 'live'); self.assertEqual(s.writes, [('a', 'PAUSED')])
    def test_bid_cut_once(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 9: (20, 12), H - 2: (16, 1)}, 'g': GOOD}), FakeStore(); go(s, m); go(s, m); self.assertEqual(s.writes, [('a', 'bid')])
if __name__ == '__main__': unittest.main()
