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

def settled(hours, a, now_h, minute):
    """Spend from hour a that is at least one hour old. Snap shows an order up to an hour late, so newer spend cannot be judged yet."""
    last = hours.get(now_h - 1, (0, 0))[0] if now_h - 1 >= a else 0
    return total(hours, a, now_h - 1)[0] + last * minute / 60

def gauge(hours, now_h, minute, day_h, since_h, p, r, winner=False):
    """Today's position of one campaign against the one rule that applies to it now.
    since_h: hour the campaign was last switched on by a person (count from there). p['line']: the highest CPA it may have.
    Returns (rule, spend, orders, settled value, value now, limit). The value is dollars for 0 and 1 order, CPA from 2 orders up."""
    start = max(day_h, since_h)
    s, o = total(hours, start, now_h + 1); old = settled(hours, start, now_h, minute)
    if o == 0: return 'zero', s, o, old, s, r['zero_winner' if winner else 'zero_new']
    if o == 1: return 'one', s, o, old, s, r['one_order_spend']
    return 'cpa', s, o, old / o, s / o, p['line']

def decide(hours, now_h, minute, day_h, since_h, p, r, winner=False):
    """What to do with one ACTIVE campaign: (rule, 'pause' | None, reason).
    The limit is held against settled spend. A campaign that runs far past it (hard_stop times the limit) is stopped without waiting."""
    rule, s, o, old, now, lim = gauge(hours, now_h, minute, day_h, since_h, p, r, winner)
    over = old > lim if rule == 'cpa' else old >= lim
    if not over and now < lim * r['hard_stop']: return None, None, ''
    if rule == 'zero': why = f'{money(s)} spent, 0 orders, limit {money(lim)} ({"winner" if winner else "new or not proven"})'
    elif rule == 'one': why = f'{money(s)} spent, only 1 order, limit {money(lim)}'
    else: why = f'{money(s)} spent, {o} orders, CPA {money(s / o)}, limit {money(lim)}'
    return rule, 'pause', why

def tracking_down(all_hours, now_h, r):
    """Money going out in every account but not one order: more likely broken tracking or a store that is down than bad ads."""
    s = o = 0
    for hours in all_hours:
        x, _ = total(hours, now_h - r['outage_hours'], now_h); _, y = total(hours, now_h - r['outage_hours'], now_h + 1); s += x; o += y
    return s >= r['outage_spend'] and o == 0
