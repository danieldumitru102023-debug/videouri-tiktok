"""Robotul de pe bursa: pariuri VIRTUALE (100 lei de joaca), niciun ban real.
Compara cotele de pe bursa SX Bet (dupa comision) cu sansa robotului si anunta pe telefon prin ntfy."""
import json, math, os, statistics as st, sys, time, urllib.request, zoneinfo, datetime as dt
D = os.path.dirname(os.path.abspath(__file__)); API = 'https://footballoddsapi.com/v1/'; RHO = -0.03999999999999987
TOPIC = os.environ.get('NTFY_TOPIC') or 'arena-daniel-4d2cc9da9a68'
BURSE = {'sx', 'polymarket', 'novig', 'betfair'}
EV_MIN, EV_MAX, CASE_MIN, PE_ZI, MIZA = 1.03, 1.15, 6, 5, .05
ALIAS = {'man utd': 'Man United', 'manchester united': 'Man United', 'manchester city': 'Man City', 'nottm forest': 'Nottingham', 'nottingham forest': 'Nottingham',
         'west bromwich': 'West Brom', 'wolves': 'Wolverhampton', 'lincoln': 'Lincoln City', 'sheffield utd': 'Sheffield United', 'queens park rangers': 'QPR'}
XG = json.load(open(D + '/xg.json'))

def cere(cale, incercari=3):
    for n in range(incercari):
        try:
            q = urllib.request.Request(API + cale, headers={'X-Api-Key': 'demo', 'Accept': 'application/json', 'User-Agent': 'robot-virtual/1.0'})
            return json.load(urllib.request.urlopen(q, timeout=60))
        except Exception as e:
            err = e; time.sleep(5 * (n + 1))
    raise err

def anunta(titlu, text):
    if os.environ.get('FARA_NTFY'): print('NTFY', titlu, '|', text); return True
    try:
        q = urllib.request.Request('https://ntfy.sh/', data=json.dumps({'topic': TOPIC, 'title': titlu, 'message': text}).encode(), headers={'Content-Type': 'application/json'})
        return urllib.request.urlopen(q, timeout=30).status == 200
    except Exception as e: print('ntfy', e); return False

def fara_marja(cote):
    """sansele fara marja casei (metoda puterii)"""
    if any(not c or c <= 1.0 for c in cote): return None
    lo, hi = .5, 3
    for _ in range(50):
        k = (lo + hi) / 2
        if sum((1 / c) ** k for c in cote) > 1: lo = k
        else: hi = k
    return [(1 / c) ** k for c in cote]

def grila(h, a):
    P = lambda l: [math.exp(-l) * l ** k / math.factorial(k) for k in range(14)]
    H, A = P(h), P(a); M = [[x * y for y in A] for x in H]
    M[0][0] *= 1 - h * a * RHO; M[0][1] *= 1 + h * RHO; M[1][0] *= 1 + a * RHO; M[1][1] *= 1 - RHO
    s = sum(map(sum, M)); return [[x / s for x in r] for r in M]

def nume(s): return ALIAS.get(s.lower(), s)

def model(f):
    L = XG.get(f['league'])
    if not L: return None
    E, n = L['echipe'], L['meciuri']; h, a = nume(f['home']), nume(f['away'])
    if h not in E or a not in E: return None
    m = sum(v[0] for v in E.values()) / len(E) / n; k = 4; q = lambda x: (x + k * m) / ((n + k) * m)
    return grila(m * 1.1 * q(E[h][0]) * q(E[a][1]), m * .9 * q(E[a][0]) * q(E[h][1]))

def semn(tip, L, x, y):
    """+1 castigat, 0 retur, -1 pierdut"""
    if tip in '1X2': return 1 if tip == ('1' if x > y else 'X' if x == y else '2') else -1
    d = {'peste': x + y - (L or 0), 'sub': (L or 0) - x - y, 'h1': x + (L or 0) - y, 'h2': y - x - (L or 0)}[tip]
    return (d > 0) - (d < 0)

def sansa_xg(M, tip, L):
    w = l = 0
    for x in range(14):
        for y in range(14):
            s = semn(tip, L, x, y); w += M[x][y] * (s > 0); l += M[x][y] * (s < 0)
    return w / (w + l)

r = lambda x: f'{x:g}'.replace('.', ',')
lei = lambda x: f'{x:.2f}'.replace('.', ',')

def piete(o):
    """{(linie, tipuri): cote}"""
    R = {}
    if o.get('1x2') and len(o['1x2']) == 3: R[(None, ('1', 'X', '2'))] = o['1x2']
    for k, t, a, b in (('ou', ('peste', 'sub'), 'over', 'under'), ('ah', ('h1', 'h2'), 'home', 'away')):
        for L, x, y in zip(*((o.get(k) or {}).get(z) or [] for z in ('lines', a, b))):
            if L * 2 == int(L * 2): R[(L, t)] = [x, y]   # fara sferturi
    return R

def eticheta(tip, L, h, a):
    s = lambda v: ('+' if v > 0 else '') + r(v)
    return {'1': h + ' câștigă', 'X': 'Egal', '2': a + ' câștigă', 'peste': f'Peste {r(L or 0)} goluri', 'sub': f'Sub {r(L or 0)} goluri',
            'h1': f'{h} cu handicap {s(L or 0)}', 'h2': f'{a} cu handicap {s(-(L or 0))}'}[tip]

def evalueaza(f):
    o = f.get('odds') or {}
    if 'sx' not in o: return []
    B = piete(o['sx']); C = [piete(v) for k, v in o.items() if k not in BURSE]; M = model(f); R = []
    for (L, T), cote in B.items():
        if any(not c or c < 1.05 for c in cote) or sum(1 / c for c in cote) > 1.12: continue  # nu e nimeni pe partea cealalta
        P = [p for p in (fara_marja(c[(L, T)]) for c in C if (L, T) in c) if p]
        if len(P) < CASE_MIN: continue
        for n, tip in enumerate(T):
            pc = st.median(p[n] for p in P); p = pc
            if M: p = .75 * pc + .25 * sansa_xg(M, tip, L)
            c = cote[n]; R.append(dict(id=f['fixture_id'], meci=f"{f['home']} – {f['away']}", liga=f['league'], data=f['kickoff'], tip=tip, L=L, c=round(c, 2),
                                       t=eticheta(tip, L, f['home'], f['away']), p=round(p, 3), pc=round(pc, 3), xg=bool(M), case=len(P), ev=round(c * p, 3)))
    return R

PROFI = ('sx', 'sbobet', 'polymarket', 'novig')
CASE = {'bet365': 'bet365', 'williamhill': 'William Hill', 'betway': 'Betway', 'flutter': 'Paddy Power / Sky Bet', 'entain': 'Ladbrokes / Coral', 'kambi': 'Unibet'}

def cu_profi(f):
    """al doilea robot: sansa = parerea profesionistilor (bursa + SBOBET), pariul se pune la casa ramasa cu cota mai mare"""
    o = f.get('odds') or {}
    if 'sx' not in o: return []
    S = {k: piete(o[k]) for k in PROFI if k in o}; C = {k: piete(o[k]) for k in CASE if k in o}; R = []
    for (L, T) in S['sx']:
        P = {}
        for k, m in S.items():
            c = m.get((L, T))
            if c and all(x and x >= 1.05 for x in c) and sum(1 / x for x in c) <= 1.08: P[k] = fara_marja(c)
        if len(P) < 2 or 'sx' not in P: continue
        for n, tip in enumerate(T):
            p = st.mean(v[n] for v in P.values())
            if max(v[n] for v in P.values()) - min(v[n] for v in P.values()) > .04: continue   # nu sunt de acord intre ei
            B = [(m[(L, T)][n], k) for k, m in C.items() if (L, T) in m and m[(L, T)][n]]
            if len(B) < 2: continue
            c, k = max(B)
            R.append(dict(id=f['fixture_id'], meci=f"{f['home']} – {f['away']}", liga=f['league'], data=f['kickoff'], tip=tip, L=L, c=round(c, 2), casa=CASE[k],
                          t=eticheta(tip, L, f['home'], f['away']), p=round(p, 3), pc=round(p, 3), profi=len(P), ev=round(c * p, 3)))
    return R

ROBOTI = [dict(fis='stare.json', nume='Bursa', em='🤖', f=evalueaza, ev=EV_MIN, salut='Robotul de pe bursă a pornit'),
          dict(fis='stare2.json', nume='Cu profesioniștii', em='🧠', f=cu_profi, ev=1.02, salut='Robotul „Cu profesioniștii” a pornit')]
zile = {}

def joaca(R, F, log, acum):
    p = f"{D}/{R['fis']}"; S = json.load(open(p)) if os.path.exists(p) else {'start': 100, 'pariuri': []}; vechi = json.dumps(S)
    azi = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d'); B = S['pariuri']; N = R['nume']
    bani = lambda: round(S['start'] + sum(b['retur'] - b['miza'] for b in B if b['rez']), 2)
    if not S.get('salut') and '--proba' not in sys.argv: S['salut'] = anunta(f"{R['em']} {R['salut']}", 'Are 100 de lei virtuali. Te anunț când pune un pariu și când iese rezultatul.')
    # 1. rezultate
    for b in [b for b in B if not b['rez'] and acum > b['data'] + 105 * 60e3]:
        z = dt.datetime.fromtimestamp(b['data'] / 1000, dt.timezone.utc).strftime('%Y-%m-%d')
        try:
            if z not in zile: zile[z] = {f['fixture_id']: f for f in cere(f'fixtures?date={z}')['fixtures']}
        except Exception as e: log['err_scor'] = str(e); continue
        f = zile[z].get(b['id'])
        if f and f.get('status') == 'finished' and f.get('home_score') is not None:
            x, y = f['home_score'], f['away_score']; s = semn(b['tip'], b['L'], x, y); b['scor'] = f'{x}–{y}'
        elif acum > b['data'] + 3 * 864e5: s = 0; b['scor'] = 'nejucat'
        else: continue
        b['rez'] = {1: 'castigat', 0: 'retur', -1: 'pierdut'}[s]; b['retur'] = round(b['miza'] * (b['c'] if s > 0 else 1 - abs(s)), 2)
        cap = {1: f"✅ Câștigat! +{lei(b['retur'] - b['miza'])} lei", 0: '↩️ Banii înapoi', -1: f"❌ Pierdut, −{lei(b['miza'])} lei"}[s]
        anunta(cap, f"{b['meci']} {b['scor']}\n{b['t']}, cota {r(b['c'])}\n{R['em']} {N}: are {lei(bani())} lei virtuali")
    # 2. pariuri noi
    A = []
    for f in F:
        if acum + 20 * 60e3 < f['kickoff'] < acum + 24 * 3600e3:
            E = R['f'](f); A += E
            for b in B:   # cota de dinaintea meciului, ca sa vedem daca a prins una buna
                if b['id'] == f['fixture_id'] and not b['rez'] and f['kickoff'] < acum + 90 * 60e3:
                    for e in E:
                        if (e['tip'], e['L']) == (b['tip'], b['L']): b['cfin'], b['pfin'] = e['c'], e['pc']
    A.sort(key=lambda x: -x['ev']); log[N] = dict(verificate=len(A), top=[[x['meci'], x['t'], x['c'], x['p'], x['pc'], x['ev'], x.get('casa')] for x in A[:10]])
    for x in A:
        if not (R['ev'] <= x['ev'] <= EV_MAX and 1.5 <= x['c'] <= 4): continue
        if x['pc'] * x['c'] < .97 or x['id'] in [b['id'] for b in B] or sum(b['ziua'] == azi for b in B) >= PE_ZI: continue
        if '--proba' in sys.argv: continue
        liber = bani() - sum(b['miza'] for b in B if not b['rez']); m = round(bani() * MIZA, 2)
        if m < 1 or m > liber: break
        x.update(ziua=azi, pus=int(acum), miza=m, rez=None, retur=None); B.append(x)
        ora = dt.datetime.fromtimestamp(x['data'] / 1000, zoneinfo.ZoneInfo('Europe/London')).strftime('%d.%m, ora %H:%M')
        anunta(f"{R['em']} Am pus {lei(m)} lei virtuali", f"{x['meci']} ({ora})\n{x['t']}, cota {r(x['c'])} {'la ' + x['casa'] if x.get('casa') else 'pe bursă'}\nȘansa: {round(100 * x['p'])}%. {N}")
    S['bani'] = bani(); json.dump(S, open(p, 'w'), ensure_ascii=False, indent=1); return vechi != json.dumps(S)

def main():
    acum = time.time() * 1000; log = {'la': int(acum)}; F = cere('odds?status=prematch')['fixtures']
    log.update(meciuri=len(F), pe_bursa=sum('sx' in (f.get('odds') or {}) for f in F), cu_xg=sum(model(f) is not None for f in F))
    nou = [joaca(R, F, log, acum) for R in ROBOTI]; u = D + '/ultima.json'
    if any(nou) or not os.path.exists(u) or acum - json.load(open(u))['la'] > 3 * 3600e3 or os.environ.get('GITHUB_EVENT_NAME') == 'push':
        json.dump(log, open(u, 'w'), ensure_ascii=False, indent=1)
    print(json.dumps(log, ensure_ascii=False))
if __name__ == '__main__': main()
