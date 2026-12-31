import copy, datetime, json, os, unittest, io, contextlib
import guard, guard_rules as G
CFG = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'guard_config.json')))
R, P = CFG['rules'], CFG['products']
NOW = datetime.datetime(2026, 12, 26, 14, 20, tzinfo=guard.TZ); H = guard.hour_of(NOW); D = H - 14
MAIN = list(CFG['accounts'])[0]

class FakeSnap:
    def __init__(self, camps, hours, broken=(), past=None):
        self.past = past or {}; self.fresh = {}; self.c, self.hrs, self.broken, self.writes = camps, hours, broken, []
    def account(self, acc, day0, now, days):
        if acc in self.broken: raise RuntimeError('503')
        return (copy.deepcopy(self.c), self.hrs, self.past) if acc == MAIN else ({}, {}, {})
    def today(self, cid, day0, now): return self.fresh.get(cid, (0, 0))
    def set_status(self, cid, want, expect):
        if self.c[cid]['status'] != expect: return False
        self.c[cid].update(status=want, updated_at=datetime.datetime.now(guard.TZ).isoformat()); self.writes.append((cid, want)); return True
class FakeStore:
    def __init__(self): self.s = {}
    def load(self): return json.loads(json.dumps(self.s))
    def save(self, s): self.s = json.loads(json.dumps(s))
    def publish(self, d): self.pub = d
def camp(name='steam x', status='ACTIVE', at='2026-12-20T00:00:00+03:00'): return {'name': name, 'status': status, 'updated_at': at}
def go(snap, store, mode='live', now=NOW, **kw):
    with contextlib.redirect_stdout(io.StringIO()): return guard.run(dict(CFG, mode=mode, freeze_until='', **kw), snap, store, now)
GOOD = {H - 1: (5, 2)}  # a healthy campaign, so that the tracking check stays quiet

class Rules(unittest.TestCase):
    def d(self, hours, prod='steam', since=0, win=False, minute=20): return G.decide(hours, H, minute, D, since, P[prod], R, win)[:2]
    def test_zero_new_and_winner(self):
        self.assertIsNone(self.d({H - 3: (7.9, 0)})[1]); self.assertEqual(self.d({H - 3: (8, 0)}), ('zero', 'pause'))
        self.assertIsNone(self.d({H - 3: (9.9, 0)}, win=True)[1]); self.assertEqual(self.d({H - 3: (10, 0)}, win=True), ('zero', 'pause'))
    def test_one_order(self): self.assertIsNone(self.d({H - 3: (13.9, 1)})[1]); self.assertEqual(self.d({H - 3: (14, 1)}, 'doulab'), ('one', 'pause'))
    def test_line_per_product(self):
        self.assertIsNone(self.d({H - 5: (16.8, 3)}, 'oil')[1]); self.assertEqual(self.d({H - 5: (17.1, 3)}, 'oil'), ('cpa', 'pause'))
        self.assertIsNone(self.d({H - 5: (23.1, 3)}, 'doulab')[1]); self.assertEqual(self.d({H - 5: (23.4, 3)}, 'doulab'), ('cpa', 'pause'))
    def test_lines_are_what_the_user_asked(self):
        want = {'doulab': 7.5, 'bathroom': 7, 'saroukh': 6.4, 'fan': 6, 'table': 5.45, 'steam': 5.4, 'oil': 5.4, 'workout': 5.1, 'speaker': 5, 'layer': 4.95}  # user Dec 31 20:39, +0.20 tolerance 21:15
        for k, v in want.items(): self.assertAlmostEqual(P[k]['line'], v + 0.2, msg=k)
    def test_last_hour_waits_for_its_orders(self):
        self.assertIsNone(self.d({H - 1: (6, 0), H: (3, 0)})[1])          # $9 spent, but only $2 of it is an hour old
        self.assertEqual(self.d({H - 2: (7, 0), H - 1: (3, 0)})[1], 'pause')  # $7 + a third of $3
        self.assertIsNone(self.d({H - 5: (12, 3), H: (8, 0)})[1])
    def test_far_over_does_not_wait(self):
        self.assertIsNone(self.d({H: (9.9, 0)})[1]); self.assertEqual(self.d({H: (10, 0)}), ('zero', 'pause')); self.assertEqual(self.d({H: (17.5, 1)}), ('one', 'pause'))
    def test_one_bad_stretch_does_not_stop_a_good_day(self): self.assertIsNone(self.d({H - 9: (20, 12), H - 4: (16, 1), H - 2: (9, 0)})[1])
    def test_winner(self):
        w = lambda *x: G.is_winner(x, P['steam'], R); self.assertTrue(w(50, 10)); self.assertFalse(w(60, 10)); self.assertFalse(w(10, 4)); self.assertFalse(w(0, 0))
    def test_person_switched_on(self): self.assertIsNone(self.d({H - 6: (15, 0), H - 1: (4, 0)}, since=H - 2)[1])
    def test_products(self):
        for n, k in {'remix 2 - oil - target - SA040501FPTO0099 - CLD': 'oil', 'layer - new vids - CLD': 'layer', 'high bd - workout clone - target - SA050201GTGM99 - CLD': 'workout', 'saroukh - new vids': 'saroukh', 'chaffat - x': 'chaffat'}.items():
            self.assertEqual(G.product_of(n, P), k)
class Runs(unittest.TestCase):
    def test_late_orders_from_day_total(self):
        h = {'a': {H - 1: (12, 2)}, 'b': {H - 1: (5, 3)}}; guard.add_late_orders(h, {'a': (12, 3), 'b': (5, 1), 'c': (0, 1)}, D, H)
        self.assertEqual(h, {'a': {H - 1: (12, 2), H: (0, 1)}, 'b': {H - 1: (5, 3)}})
    def test_dry_never_writes_and_logs_once(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 1: (12, 0)}, 'g': GOOD}), FakeStore()
        go(s, m, 'dry'); go(s, m, 'dry'); self.assertEqual(s.writes, []); self.assertEqual([x['act'] for x in m.s['log']], ['pause'])
    def test_pause_then_revive_once(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 1: (12, 0)}, 'g': GOOD}), FakeStore()
        go(s, m); self.assertEqual(s.writes, [('a', 'PAUSED')])
        s.hrs['a'][H] = (0, 3); go(s, m); self.assertEqual(s.writes[-1], ('a', 'ACTIVE'))
        s.hrs['a'][H] = (20, 3); go(s, m, now=NOW + datetime.timedelta(hours=1)); self.assertEqual(s.writes[-1], ('a', 'PAUSED'))
        s.hrs['a'][H] = (20, 30); go(s, m, now=NOW + datetime.timedelta(hours=1)); self.assertEqual(len(s.writes), 3)
    def test_winner_gets_more_room(self):
        s, m = FakeSnap({'a': camp(), 'b': camp(), 'g': camp()}, {'a': {H - 3: (9, 0)}, 'b': {H - 3: (9, 0)}, 'g': GOOD}, past={'a': (50, 10)}), FakeStore()
        go(s, m); self.assertEqual(s.writes, [('b', 'PAUSED')])
    def test_checks_for_new_orders_before_pausing_and_reviving(self):
        s, m = FakeSnap({'a': camp(), 'b': camp(), 'g': camp()}, {'a': {H - 1: (12, 0)}, 'b': {H - 1: (12, 0)}, 'g': GOOD}), FakeStore(); s.fresh = {'a': (12, 3)}
        go(s, m); self.assertEqual(s.writes, [('b', 'PAUSED')]); s.fresh['b'] = (12, 3); go(s, m); self.assertEqual(s.writes[-1], ('b', 'ACTIVE'))
    def test_leaves_what_a_person_paused(self):
        s, m = FakeSnap({'a': camp(status='PAUSED'), 'g': camp()}, {'a': {H - 1: (12, 6)}, 'g': GOOD}), FakeStore(); go(s, m); self.assertEqual(s.writes, [])
    def test_person_switches_it_back_on(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 3: (12, 0)}, 'g': GOOD}), FakeStore(); go(s, m)
        s.c['a'].update(status='ACTIVE', updated_at=(NOW + datetime.timedelta(minutes=5)).isoformat()); st = m.s['camps']['a']; st['at'] = NOW.isoformat()
        go(s, m, now=NOW + datetime.timedelta(minutes=30)); self.assertEqual(len(s.writes), 1)
        s.hrs['a'][H + 1] = (10.5, 0); go(s, m, now=NOW + datetime.timedelta(hours=3)); self.assertEqual(len(s.writes), 2)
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
    def test_freeze_does_not_forget(self):
        s, m = FakeSnap({'a': camp(), 'b': camp(), 'g': camp()}, {'a': {H - 9: (20, 12), H - 2: (16, 1)}, 'b': {H - 1: (12, 0)}, 'g': GOOD}), FakeStore()
        go(s, m); n = list(s.writes); go(s, m, 'dry'); go(s, m); self.assertEqual(s.writes, n); self.assertEqual(n, [('b', 'PAUSED')])
        self.assertEqual(m.s['camps']['b']['off'], 'zero')
    def test_one_late_order_gives_it_the_one_order_limit(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 3: (9, 0)}, 'g': GOOD}), FakeStore(); go(s, m); s.fresh = {'a': (9, 1)}
        go(s, m); self.assertEqual(s.writes, [('a', 'PAUSED'), ('a', 'ACTIVE')])
    def test_public_status_has_no_names_or_money(self):
        s, m = FakeSnap({'a': camp(), 'g': camp()}, {'a': {H - 3: (9, 0)}, 'g': GOOD}), FakeStore(); go(s, m, 'dry')
        self.assertEqual(set(m.pub), {'t', 'mode', 'paused', 'revived', 'watching', 'failed'}); self.assertEqual((m.pub['mode'], m.pub['paused'], m.pub['watching']), ('dry', 1, 2)); self.assertEqual((m.s['log'][0]['s'], m.s['log'][0]['o'], m.s['log'][0]['lim']), (9, 0, 8))
        self.assertEqual([x['id'] for x in m.s['board']], ['a', 'g'])
if __name__ == '__main__': unittest.main()
