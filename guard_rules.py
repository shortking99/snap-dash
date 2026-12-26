"""Loss-guard rules. Pure functions, no network, so they can be tested and replayed on past days.

A campaign's history is `hours`: {hour_number: (spend, orders)}, hour_number = whole hours since the epoch in KSA time.
The current hour is never finished, and its orders may still be on their way."""
import re

def product_of(name, products):
    m = re.search(r'SA[0-9A-Z]{6,}', name or '')
    if m:
        for k, p in products.items():
            if m[0] in p['sku']: return k
    low = (name or '').lower()
    for k, p in products.items():
        if any(w in low for w in p['words']): return k
    return 'other'

def total(hours, a, b):
    """Spend and orders from hour a up to but not including hour b."""
    s = o = 0
    for h, (x, y) in hours.items():
        if a <= h < b: s += x; o += y
    return s, o

def cpa(s, o): return s / o if o else None
def money(v): return f'${v:.2f}'

def is_winner(past, p, r):
    """past = (spend, orders) over the days before today. A winner has real orders behind it at or under its breakeven."""
    s, o = past
    return o >= r['winner_orders'] and s / o <= p['breakeven']

def decide(hours, now_h, day_h, since_h, p, r, cut_h=None, winner=False):
    """What to do with one ACTIVE campaign.
    now_h: current hour. day_h: first hour of today. since_h: hour the campaign was last switched on by a person (count from there).
    cut_h: hour of today's bid cut by the guard, if any. winner: see is_winner. p['line']: the highest CPA this product may have.
    Returns (rule, 'pause' | 'cut' | None, reason)."""
    start = max(day_h, since_h)
    s, o = total(hours, start, now_h + 1)
    kind = 'winner' if winner else 'new or not proven'
    if o == 0 and s >= r['zero_winner' if winner else 'zero_new']:
        return 'zero', 'pause', f'{money(s)} spent, 0 orders ({kind})'
    if o == 1 and s >= r['one_order_spend']:
        return 'one', 'pause', f'{money(s)} spent, only 1 order'
    if o >= 2:
        # From 3 orders up the unfinished hour's spend is left out: its orders may not have arrived yet.
        judged = total(hours, start, now_h)[0] if o >= 3 else s
        if judged / o > p['line']:
            return 'cpa', 'pause', f'{money(s)} spent, {o} orders, CPA {money(judged / o)} over {money(p["line"])}'
    if o == 0 and s >= r['carry_today_min']:
        s2, o2 = total(hours, max(day_h - 24, since_h), now_h + 1)
        if o2 == 0 and s2 >= r['carry_spend']:
            return 'carry', 'pause', f'{money(s2)} spent yesterday and today, 0 orders'
    if cut_h is not None:
        s3, _ = total(hours, max(cut_h + 1, start), now_h); o3 = total(hours, cut_h, now_h + 1)[1]
        if s3 >= r['after_cut_spend'] and (o3 == 0 or s3 / o3 > p['line']):
            return 'cold2', 'pause', f'{money(s3)} and {o3} orders since the bid cut, still over {money(p["line"])}'
        return None, None, ''
    w = max(now_h - r['cold_hours'], since_h)
    s4 = total(hours, w, now_h)[0]; o4 = total(hours, w, now_h + 1)[1]
    if s4 >= r['cold_spend'] and (o4 == 0 or s4 / o4 > p['line']):
        return 'cold', 'cut', f'last {now_h - w}h: {money(s4)}, {o4} orders, over {money(p["line"])}'
    return None, None, ''

def can_revive(hours, day_h, since_h, now_h, p):
    """A campaign the guard paused today: did late orders bring it back under its line?"""
    s, o = total(hours, max(day_h, since_h), now_h + 1)
    return bool(o) and s / o <= p['line'], s, o

def tracking_down(all_hours, now_h, r):
    """Money going out in every account but not one order: more likely broken tracking or a store that is down than bad ads."""
    s = o = 0
    for hours in all_hours:
        x, _ = total(hours, now_h - r['outage_hours'], now_h); _, y = total(hours, now_h - r['outage_hours'], now_h + 1); s += x; o += y
    return s >= r['outage_spend'] and o == 0
