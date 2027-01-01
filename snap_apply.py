"""Apply a small list of approved Snap changes (pause campaign, set campaign ACTIVE, adjust ad squad bid). Prints no secrets."""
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
ops = json.load(open(sys.argv[1]))
for op in ops:
    if op['type'] == 'dump_ads':
        for cid in op['ids']:
            c, j = call('GET', f"{B}/campaigns/{cid}/ads?limit=1000")
            if c != 200: print('ADSDUMP_ERR', cid[:8], c, str(j)[:200]); continue
            for x in j.get('ads', []):
                a = x['ad']; print('ADSDUMP', json.dumps({'c': cid, 'id': a['id'], 'n': a.get('name'), 's': a.get('status'), 'sq': a.get('ad_squad_id'), 'cr': a.get('creative_id'), 'd': a.get('delivery_status')}))
        continue
    if op['type'] == 'ad_status':
        for aid in op['ids']:
            c, j = call('GET', f"{B}/ads/{aid}")
            if c != 200: print('AD_ERR', aid[:8], c); continue
            a = j['ads'][0]['ad']; old = a['status']; a['status'] = op['status']
            c2, j2 = call('PUT', f"{B}/adsquads/{a['ad_squad_id']}/ads", {'ads': [a]})
            ok = c2 == 200 and j2['ads'][0]['sub_request_status'] == 'SUCCESS'
            c3, j3 = call('GET', f"{B}/ads/{aid}")
            print('ADSET', aid[:8], old, '->', op['status'], 'ok' if ok else ('FAIL ' + str(j2)[:200]), 'now', j3['ads'][0]['ad']['status'] if c3 == 200 else '?')
        continue
    if op['type'] == 'bid_budget':
        for sid in op['ids']:
            c, j = call('GET', f"{B}/adsquads/{sid}")
            if c != 200: print('BB_ERR', sid[:8], c); continue
            o = j['adsquads'][0]['adsquad']; st = o.get('bid_strategy')
            tgt = {'LOWEST_COST_WITH_MAX_BID': (5500000, 55000000), 'TARGET_COST': (3900000, 78000000)}.get(st)
            ob, obu = o.get('bid_micro'), o.get('daily_budget_micro')
            if not tgt: print('BB_SKIP', sid, st, ob, obu, o.get('name')); continue
            line = f"BB {sid} {st} bid {ob/1e6}->{tgt[0]/1e6} budget {obu/1e6}->{tgt[1]/1e6} {o.get('campaign_id','')[:8]} {o.get('name','')[:30]}"
            if op.get('dry'): print(line, 'DRY'); continue
            o['bid_micro'], o['daily_budget_micro'] = tgt
            c2, j2 = call('PUT', f"{B}/campaigns/{o['campaign_id']}/adsquads", {'adsquads': [o]})
            ok = c2 == 200 and j2['adsquads'][0]['sub_request_status'] == 'SUCCESS'
            c3, j3 = call('GET', f"{B}/adsquads/{sid}"); r = j3['adsquads'][0]['adsquad'] if c3 == 200 else {}
            print(line, 'ok' if ok else 'FAIL ' + str(j2)[:200], 'now', r.get('bid_micro'), r.get('daily_budget_micro'), r.get('status'))
        continue
    if op['type'] == 'diag':
        c, j = call('GET', f"{B}/campaigns/{op['campaign']}"); o = j['campaigns'][0]['campaign'] if c == 200 else {}
        print('DIAG campaign', {k: o.get(k) for k in ('status','delivery_status','start_time','end_time','daily_budget_micro','lifetime_spend_cap_micro')})
        c, j = call('GET', f"{B}/adsquads/{op['squad']}"); o = j['adsquads'][0]['adsquad'] if c == 200 else {}
        print('DIAG squad', {k: o.get(k) for k in ('status','delivery_status','start_time','end_time','bid_strategy','daily_budget_micro','lifetime_budget_micro','optimization_goal','billing_event','placement_v2')})
        c, j = call('GET', f"{B}/campaigns/{op['campaign']}/ads?limit=1000")
        for x in (j.get('ads', []) if c == 200 else []):
            a = x['ad']; print('DIAG ad', a['id'][:8], a.get('name'), a.get('status'), a.get('review_status'), a.get('review_status_details'), a.get('delivery_status'))
        c, j = call('GET', f"{B}/adaccounts/{op['account']}"); o = j['adaccounts'][0]['adaccount'] if c == 200 else {}
        print('DIAG account', {k: o.get(k) for k in ('status','currency','funding_source_ids','advertiser','billing_type','test','regulations')})
        continue
    if op['type'] == 'rename_campaigns':
        for cid, newname in op['map'].items():
            c, j = call('GET', f"{B}/campaigns/{cid}")
            if c != 200: print('REN_ERR', cid[:8], c); continue
            o = j['campaigns'][0]['campaign']; old = o['name']
            if old == newname: print('REN same', cid[:8]); continue
            o['name'] = newname
            c2, j2 = call('PUT', f"{B}/adaccounts/{o['ad_account_id']}/campaigns", {'campaigns': [o]})
            ok = c2 == 200 and j2['campaigns'][0]['sub_request_status'] == 'SUCCESS'
            c3, j3 = call('GET', f"{B}/campaigns/{cid}"); r = j3['campaigns'][0]['campaign'] if c3 == 200 else {}
            print('REN', cid[:8], 'ok' if ok else 'FAIL ' + str(j2)[:200], json.dumps(old), '->', json.dumps(r.get('name')), r.get('status'))
        continue
    if op['type'] == 'campaign_urls':
        for cid in op['ids']:
            c, j = call('GET', f"{B}/campaigns/{cid}/ads?limit=50")
            if c != 200: print('CURL_ERR', cid[:8], c); continue
            seen = {}
            for x in j.get('ads', [])[:50]:
                a = x['ad']; cr = a.get('creative_id')
                if cr in seen: continue
                c2, j2 = call('GET', f"{B}/creatives/{cr}")
                o = j2['creatives'][0]['creative'] if c2 == 200 else {}
                wp = o.get('web_view_properties') or {}
                seen[cr] = (wp.get('url') or '').split('?')[0].replace('https://www.souqlak.store', '').replace('https://souqlak.store', '')
                if len(seen) >= 3: break
            print('CURL', cid[:8], json.dumps(sorted(set(seen.values()))))
        continue
    if op['type'] == 'creative_urls':
        for aid in op['ids']:
            c, j = call('GET', f"{B}/ads/{aid}")
            if c != 200: print('CU_ERR', aid[:8]); continue
            cr = j['ads'][0]['ad'].get('creative_id'); c2, j2 = call('GET', f"{B}/creatives/{cr}")
            o = j2['creatives'][0]['creative'] if c2 == 200 else {}
            wp = o.get('web_view_properties') or {}
            print('CU', aid[:8], cr[:8], wp.get('url'))
        continue
    if op['type'] == 'creative_info':
        for crid in op['ids']:
            c, j = call('GET', f"{B}/creatives/{crid}")
            o = j['creatives'][0]['creative'] if c == 200 else {}
            wp = o.get('web_view_properties') or {}
            print('CRINFO', json.dumps({'id': crid, 'n': o.get('name'), 'h': o.get('headline'), 'm': o.get('top_snap_media_id'), 'u': wp.get('url'), 'b': o.get('brand_name')}))
        continue
    if op['type'] == 'show_squads':
        for sid in op['ids']:
            c, j = call('GET', f"{B}/adsquads/{sid}")
            o = j['adsquads'][0]['adsquad'] if c == 200 else {}
            print('SHOW', sid[:8], o.get('bid_strategy'), o.get('bid_micro'), o.get('status'), o.get('delivery_status'))
        continue
    if op['type'] == 'raise_tc_all':
        n_ok = n_fail = n_skip = 0
        from collections import Counter
        strat = Counter()
        for acc in op['accounts']:
            c, j = call('GET', f"{B}/adaccounts/{acc}/campaigns?limit=1000")
            camps = [x['campaign'] for x in j.get('campaigns', [])] if c == 200 else []
            for cp in camps:
                if cp['status'] != 'ACTIVE': continue
                c, j = call('GET', f"{B}/campaigns/{cp['id']}/adsquads?limit=1000")
                if c != 200: print('ERR squads', cp['id'][:8], c); continue
                for sq in [x['adsquad'] for x in j.get('adsquads', [])]:
                    ds = sq.get('delivery_status') or []
                    if sq['status'] != 'ACTIVE' or 'VALID' not in ds: continue
                    bs = sq.get('bid_strategy'); strat[bs] += 1
                    if bs != 'TARGET_COST': n_skip += 1; continue
                    old = sq['bid_micro']; new = old + op['delta_micro']
                    sq['bid_micro'] = new
                    c2, j2 = call('PUT', f"{B}/campaigns/{cp['id']}/adsquads", {'adsquads': [sq]})
                    ok = c2 == 200 and j2['adsquads'][0]['sub_request_status'] == 'SUCCESS'
                    rb = None
                    if ok:
                        c3, j3 = call('GET', f"{B}/adsquads/{sq['id']}")
                        rb = j3['adsquads'][0]['adsquad']['bid_micro'] / 1e6 if c3 == 200 else None
                    n_ok += ok; n_fail += (not ok)
                    print('TC', cp['id'][:8], sq['id'][:8], old/1e6, '->', new/1e6, 'readback', rb, 'OK' if ok else ('FAIL %s' % str(j2)[:200]))
        print('TC_STRATEGIES', dict(strat))
        print('TC_SUMMARY ok', n_ok, 'fail', n_fail, 'skipped_non_target_cost', n_skip)
        continue
    if op['type'] == 'cut_all':
        n_ok = n_fail = n_skip = 0
        for acc in op['accounts']:
            c, j = call('GET', f"{B}/adaccounts/{acc}/campaigns?limit=1000")
            camps = [x['campaign'] for x in j.get('campaigns', [])] if c == 200 else []
            for cp in camps:
                if cp['status'] != 'ACTIVE': continue
                c, j = call('GET', f"{B}/campaigns/{cp['id']}/adsquads?limit=1000")
                if c != 200: print('ERR squads', cp['id'][:8], c); continue
                for sq in [x['adsquad'] for x in j.get('adsquads', [])]:
                    ds = sq.get('delivery_status') or []
                    if sq['status'] != 'ACTIVE': continue
                    if 'VALID' not in ds: n_skip += 1; continue
                    old = sq['bid_micro']; new = old - op['cut_micro']
                    sq['bid_micro'] = new
                    c2, j2 = call('PUT', f"{B}/campaigns/{cp['id']}/adsquads", {'adsquads': [sq]})
                    ok = c2 == 200 and j2['adsquads'][0]['sub_request_status'] == 'SUCCESS'
                    n_ok += ok; n_fail += (not ok)
                    print('CUT', cp['id'][:8], sq['id'][:8], old/1e6, '->', new/1e6, 'OK' if ok else ('FAIL %s' % str(j2)[:200]))
        print('CUT_SUMMARY ok', n_ok, 'fail', n_fail, 'skipped_no_active_ads', n_skip)
        continue
    if op['type'] == 'budget_pct_all':
        n_ok = n_fail = n_skip = 0
        for acc in op['accounts']:
            c, j = call('GET', f"{B}/adaccounts/{acc}/campaigns?limit=1000")
            camps = [x['campaign'] for x in j.get('campaigns', [])] if c == 200 else []
            for cp in camps:
                if cp['status'] != 'ACTIVE': continue
                c, j = call('GET', f"{B}/campaigns/{cp['id']}/adsquads?limit=1000")
                if c != 200: print('ERR squads', cp['id'][:8], c); continue
                for sq in [x['adsquad'] for x in j.get('adsquads', [])]:
                    ds = sq.get('delivery_status') or []
                    if sq['status'] != 'ACTIVE': continue
                    if 'VALID' not in ds: n_skip += 1; continue
                    old = sq['daily_budget_micro']; new = max(int(round(old * op['factor'] / 10000)) * 10000, 20000000)
                    if new == old: n_skip += 1; continue
                    sq['daily_budget_micro'] = new
                    c2, j2 = call('PUT', f"{B}/campaigns/{cp['id']}/adsquads", {'adsquads': [sq]})
                    ok = c2 == 200 and j2['adsquads'][0]['sub_request_status'] == 'SUCCESS'
                    n_ok += ok; n_fail += (not ok)
                    print('BUD', cp['id'][:8], sq['id'][:8], old/1e6, '->', new/1e6, 'OK' if ok else ('FAIL %s' % str(j2)[:200]))
        print('BUD_SUMMARY ok', n_ok, 'fail', n_fail, 'skipped', n_skip)
        continue
    if op['type'] == 'boost_campaigns':
        n_ok = n_fail = 0
        for cid in op['ids']:
            c, j = call('GET', f"{B}/campaigns/{cid}/adsquads?limit=1000")
            if c != 200: print('ERR squads', cid[:8], c); continue
            for sq in [x['adsquad'] for x in j.get('adsquads', [])]:
                ds = sq.get('delivery_status') or []
                if sq['status'] != 'ACTIVE' or 'VALID' not in ds: continue
                ob, obud = sq['bid_micro'], sq['daily_budget_micro']
                sq['bid_micro'] = ob + op.get('delta_micro', 0)
                sq['daily_budget_micro'] = int(round(obud * op.get('budget_factor', 1) / 10000)) * 10000
                c2, j2 = call('PUT', f"{B}/campaigns/{cid}/adsquads", {'adsquads': [sq]})
                ok = c2 == 200 and j2['adsquads'][0]['sub_request_status'] == 'SUCCESS'
                n_ok += ok; n_fail += (not ok)
                print('BOOST', cid[:8], sq['id'][:8], 'bid', ob/1e6, '->', sq['bid_micro']/1e6, 'bud', obud/1e6, '->', sq['daily_budget_micro']/1e6, 'OK' if ok else ('FAIL %s' % str(j2)[:200]))
        print('BOOST_SUMMARY ok', n_ok, 'fail', n_fail)
        continue
    if op['type'] == 'delete_campaign':
        c, j = call('GET', f"{B}/campaigns/{op['id']}")
        if c != 200: print('DEL', op['id'][:8], 'GET', c); continue
        o = j['campaigns'][0]['campaign']
        if o['status'] != 'PAUSED': print('DEL', op['id'][:8], 'skip not paused', o['status']); continue
        c, j = call('DELETE', f"{B}/campaigns/{op['id']}")
        print('DEL', op['id'][:8], o['name'][:30], c, ('OK' if c == 200 else str(j)[:150])); continue
    if op['type'] == 'raise_campaigns':
        n_ok = n_fail = n_skip = 0
        for cid in op['ids']:
            c, j = call('GET', f"{B}/campaigns/{cid}/adsquads?limit=1000")
            if c != 200: print('ERR squads', cid[:8], c); continue
            for sq in [x['adsquad'] for x in j.get('adsquads', [])]:
                ds = sq.get('delivery_status') or []
                if sq['status'] != 'ACTIVE' or 'INVALID_AD_SQUAD_HAS_NO_ACTIVE_ADS' in ds: n_skip += 1; continue
                old = sq['bid_micro']; new = old + op['delta_micro']
                sq['bid_micro'] = new
                c2, j2 = call('PUT', f"{B}/campaigns/{cid}/adsquads", {'adsquads': [sq]})
                ok = c2 == 200 and j2['adsquads'][0]['sub_request_status'] == 'SUCCESS'
                n_ok += ok; n_fail += (not ok)
                print('RAISE', cid[:8], sq['id'][:8], old/1e6, '->', new/1e6, 'OK' if ok else ('FAIL %s' % str(j2)[:200]))
        print('RAISE_SUMMARY ok', n_ok, 'fail', n_fail, 'skipped', n_skip)
        continue
    if op['type'] == 'ad_info':
        c, j = call('GET', f"{B}/ads/{op['id']}"); a = j['ads'][0]['ad'] if c == 200 else {}
        print('AD', op['id'][:8], {k: a.get(k) for k in ('status','review_status','review_status_details','delivery_status')}); continue
    if op['type'] == 'campaign':
        c, j = call('GET', f"{B}/campaigns/{op['id']}")
        o = j['campaigns'][0]['campaign']
        print('CAMPAIGN', o['id'][:8], o['name'][:40], 'status', o['status'], '->', op['status'])
        if o['status'] == op['status']: print('  already'); continue
        o['status'] = op['status']
        c, j = call('PUT', f"{B}/adaccounts/{o['ad_account_id']}/campaigns", {'campaigns': [o]})
        print('  PUT', c, (j if c != 200 else j['campaigns'][0]['sub_request_status']))
        c, j = call('GET', f"{B}/campaigns/{op['id']}"); print('  now', j['campaigns'][0]['campaign']['status'])
    else:
        c, j = call('GET', f"{B}/adsquads/{op['id']}")
        o = j['adsquads'][0]['adsquad']
        old = o['bid_micro']; new = old + op.get('delta_micro', 0)
        if 'status' in op:
            print('  status', o['status'], '->', op['status']); o['status'] = op['status']
        print('SQUAD', o['id'][:8], o['name'][:30], 'bid', old / 1e6, '->', new / 1e6, 'status', o['status'])
        if op.get('expect_old') and old != op['expect_old']: print('  unexpected old bid, skipping'); continue
        o['bid_micro'] = new
        if 'budget_micro' in op: print('  budget', o['daily_budget_micro']/1e6, '->', op['budget_micro']/1e6); o['daily_budget_micro'] = op['budget_micro']
        c, j = call('PUT', f"{B}/campaigns/{o['campaign_id']}/adsquads", {'adsquads': [o]})
        print('  PUT', c, (j if c != 200 else j['adsquads'][0]['sub_request_status']))
        c, j = call('GET', f"{B}/adsquads/{op['id']}"); print('  now bid', j['adsquads'][0]['adsquad']['bid_micro'] / 1e6)
