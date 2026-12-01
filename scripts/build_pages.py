#!/usr/bin/env python3
"""Generate static SEO pages (stocks, mutual funds, market today) from the Trace API.

Usage: python3 scripts/build_pages.py [--limit N]

Writes stocks/, mutual-funds/, market-today/ and sitemap.xml at the repo root.
Each section is built in a temp dir and swapped in only if at least 90% of its
pages built, so a flaky API run never wipes the live pages.
"""
import argparse, datetime as dt, html, json, re, shutil, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SITE = 'https://tracefinance.in'
API = 'https://api.tracefinance.in/api/v1'
PLAY = 'https://play.google.com/store/apps/details?id=com.chhekur.trace'
ROOT = Path(__file__).resolve().parent.parent
TODAY = dt.date.today().isoformat()
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
NOW = dt.datetime.now(IST)
STOCK_INDICES = ['NIFTY 200', 'NIFTY MIDSMALLCAP 400', 'NIFTY MICROCAP 250', 'NIFTY 50', 'NIFTY NEXT 50', 'NIFTY BANK',
                 'NIFTY IT', 'NIFTY PHARMA', 'NIFTY AUTO', 'NIFTY FMCG', 'NIFTY METAL', 'NIFTY ENERGY', 'NIFTY REALTY',
                 'NIFTY PSU BANK', 'NIFTY INDIA DEFENCE', 'NIFTY MEDIA', 'NIFTY CHEMICALS', 'NIFTY CONSUMER DURABLES',
                 'NIFTY OIL & GAS', 'NIFTY HEALTHCARE INDEX', 'NIFTY FINANCIAL SERVICES', 'NIFTY INFRASTRUCTURE']
esc = html.escape


# ── fetching ─────────────────────────────────────────────────────────────
def get(path, **params):
    url = API + path + ('?' + urllib.parse.urlencode(params) if params else '')
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'trace-site-builder/1.0'})
            with urllib.request.urlopen(req, timeout=30) as r:
                j = json.load(r)
            if not j.get('success'):
                raise RuntimeError(j.get('error'))
            return j['data']
        except Exception as e:
            if attempt == 3:
                print(f'  ! {path} {params}: {e}', file=sys.stderr)
                return None
            time.sleep(1.5 * (attempt + 1))


def pmap(fn, items, workers=8):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, items))


# ── formatting ───────────────────────────────────────────────────────────
def inr(x, dec=0):
    """Indian digit grouping: 1234567.8 -> ₹12,34,568"""
    neg, x = x < 0, abs(x)
    s = f'{x:.{dec}f}'
    whole, _, frac = s.partition('.')
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r'(\d)(?=(\d{2})+$)', r'\1,', head)
        whole = head + ',' + tail
    return ('−' if neg else '') + '₹' + whole + ('.' + frac if frac else '')


def pct(x, dec=1):
    return f'{x:.{dec}f}%'


def slug(s):
    return re.sub(r'-+', '-', re.sub(r'[^a-z0-9]+', '-', s.lower().replace('&', ' and '))).strip('-')


def nice_index(s):
    s = re.sub(r'^NIFTY\s+', '', s or '', flags=re.I)
    s = re.sub(r'\s+INDEX$', '', s, flags=re.I)
    return ' '.join(w.upper() if re.match(r'^(IT|FMCG|PSU|PSE|CPSE|MNC|EV|US)$', w, re.I) or re.search(r'\d', w)
                    else w.capitalize() for w in s.split())


# ── page shell ───────────────────────────────────────────────────────────
def page(path, title, desc, body, crumbs, faqs=(), extra_ld=()):
    url = SITE + path
    graph = [
        {'@type': 'WebPage', '@id': url, 'url': url, 'name': title, 'description': desc, 'inLanguage': 'en-IN',
         'dateModified': TODAY, 'isPartOf': {'@id': SITE + '/#website'}, 'publisher': {'@id': SITE + '/#org'}},
        {'@type': 'BreadcrumbList', 'itemListElement': [
            {'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': SITE + p} for i, (n, p) in enumerate(crumbs)]},
        *extra_ld,
    ]
    if faqs:
        graph.append({'@type': 'FAQPage', 'mainEntity': [
            {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faqs]})
    ld = json.dumps({'@context': 'https://schema.org', '@graph': graph}, ensure_ascii=False).replace('</', '<\\/')
    crumb_html = ' <span>/</span> '.join(
        f'<a href="{p}">{esc(n)}</a>' if i < len(crumbs) - 1 else f'<span aria-current="page">{esc(n)}</span>'
        for i, (n, p) in enumerate(crumbs))
    faq_html = ''
    if faqs:
        faq_html = '<section class="faq"><h2>Questions, answered plainly</h2>' + ''.join(
            f'<details><summary><h3>{esc(q)}</h3><span class="fx" aria-hidden="true">+</span></summary><p>{esc(a)}</p></details>'
            for q, a in faqs) + '</section>'
    return f'''<!DOCTYPE html>
<html lang="en-IN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
<meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1">
<link rel="canonical" href="{url}">
<meta name="theme-color" content="#000000">
<meta name="google-play-app" content="app-id=com.chhekur.trace">
<meta property="og:type" content="article">
<meta property="og:site_name" content="Trace">
<meta property="og:locale" content="en_IN">
<meta property="og:url" content="{url}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta name="twitter:card" content="summary">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@500;600;700;800&display=swap">
<link rel="stylesheet" href="/assets/pages.css">
<script type="application/ld+json">{ld}</script>
</head>
<body>
<header class="top"><div class="wrap">
<a class="logo" href="/">trace<span>.</span></a>
<nav><a href="/market-today/">Market today</a><a href="/stocks/">Stocks</a><a href="/mutual-funds/">Mutual funds</a><a class="cta" href="{PLAY}">Get the app</a></nav>
</div></header>
<main class="wrap">
<p class="crumbs">{crumb_html}</p>
{body}
{faq_html}
<section class="get"><h2>Skip the jargon. Keep the meaning.</h2><p>Live scores, trade calls and portfolio advice in plain words. Free on Android.</p><a class="btn" href="{PLAY}">Get it on Google Play</a></section>
</main>
<footer><div class="wrap">
<p><a class="logo" href="/">trace<span>.</span></a> © {NOW.year} Owlify Labs · <a href="/market-today/">Market today</a> · <a href="/stocks/">Stocks</a> · <a href="/mutual-funds/">Mutual funds</a></p>
<p class="fine">Trace is a stock market analysis app. It is not a broker or an investment adviser, and nothing here is a recommendation to buy or sell. Mutual fund investments are subject to market risks. Data updated {NOW.strftime("%d %b %Y")}.</p>
</div></footer>
</body>
</html>
'''


def write(base, rel, text):
    f = base / rel / 'index.html'
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


def swap(tmp, name, built, expected):
    if expected and built / expected < 0.9:
        print(f'  ! {name}: only {built}/{expected} built, keeping previous pages', file=sys.stderr)
        shutil.rmtree(tmp)
        return False
    dest = ROOT / name
    if dest.exists():
        shutil.rmtree(dest)
    tmp.rename(dest)
    return True


# ── stocks ───────────────────────────────────────────────────────────────
def biz_word(s):
    return 'strong' if s >= 70 else 'average' if s >= 40 else 'weak'


def chart_word(s):
    return 'strong' if s >= 80 else 'decent' if s >= 60 else 'weak'


def verdict(biz, tech):
    b = {'strong': 'A strong business', 'average': 'An average business', 'weak': 'A weak business'}[biz_word(biz)]
    c = {'strong': 'a strong price trend', 'decent': 'a steady price trend', 'weak': 'a weak price trend'}[chart_word(tech)]
    return f'{b} with {c}.'


def stock_facts(d, m):
    name, out = d['name'], []
    price, hi, lo = d.get('current_price'), d.get('high_52w'), d.get('low_52w')
    if price and hi and lo:
        out.append(f'Trades at {inr(price, 2)}: {pct((hi - price) / hi * 100)} below its 52-week high of {inr(hi, 2)} '
                   f'and {pct((price - lo) / lo * 100)} above its 52-week low of {inr(lo, 2)}.')
    v = m.get('valuation') or {}
    if v.get('stock_pe') and v.get('industry_pe'):
        word = {'overvalued': 'Pricier than', 'undervalued': 'Cheaper than'}.get(v.get('rating'), 'Priced in line with')
        out.append(f'{word} other {v.get("industry", "industry")} companies: a P/E of {v["stock_pe"]:.1f} against '
                   f'{v["industry_pe"]:.1f} for its {v.get("industry_peers", "")} peers. P/E is how many rupees you pay for '
                   f'each rupee of yearly profit.'.replace('  ', ' '))
    g = m.get('earnings_growth') or {}
    if g.get('profit_growth_yoy_pct') is not None and g.get('revenue_growth_yoy_pct') is not None:
        p, r = g['profit_growth_yoy_pct'], g['revenue_growth_yoy_pct']
        out.append(f'Over the last year, profit {"grew" if p >= 0 else "fell"} {pct(abs(p))} and sales '
                   f'{"grew" if r >= 0 else "fell"} {pct(abs(r))}.')
    roe = (m.get('roe') or {}).get('value')
    if roe is not None:
        out.append(f'Earns {inr(roe, 1)} a year for every ₹100 of its shareholders’ money (return on equity {pct(roe)}).')
    de = (m.get('debt_to_equity') or {}).get('value')
    if de is not None:
        word = 'low' if de < 0.5 else 'manageable' if de < 1.5 else 'high'
        out.append(f'Debt is {word}: {de:.2f} rupees of debt for every rupee of shareholders’ money.')
    io = m.get('institutional_ownership') or {}
    fii, dii = io.get('fii') or {}, io.get('dii') or {}
    if fii.get('current_pct') is not None and dii.get('current_pct') is not None:
        t = lambda x: {'increasing': 'rising', 'decreasing': 'falling'}.get(x.get('trend'), 'steady')
        out.append(f'Foreign funds own {pct(fii["current_pct"])} ({t(fii)}) and Indian funds own '
                   f'{pct(dii["current_pct"])} ({t(dii)}).')
    tc = m.get('technicals') or {}
    if tc.get('ema55_distance') is not None:
        dist, slope = tc['ema55_distance'], (tc.get('ema55_slope') or '').lower()
        out.append(f'The price is {pct(abs(dist))} {"above" if dist >= 0 else "below"} its 55-day average'
                   + (f', which is {slope}.' if slope in ('rising', 'falling') else '.'))
    return out


def build_stocks(limit):
    print('stocks: listing indices')
    members = {}
    for idx in STOCK_INDICES:
        r = get('/market/stocks', index=idx)
        if r is None:
            print('  ! stocks: index list incomplete, keeping previous pages', file=sys.stderr)
            return None
        for s in r.get('stocks', []):
            members.setdefault(s['symbol'], []).append(idx)
    symbols = sorted(members)[:limit] if limit else sorted(members)
    print(f'stocks: fetching {len(symbols)}')

    def fetch(sym):
        d, m = get(f'/stocks/{urllib.parse.quote(sym)}', market='india'), get(f'/stocks/{urllib.parse.quote(sym)}/metrics', market='india')
        return (sym, d, m) if d and m and d.get('name') else None

    rows = [r for r in pmap(fetch, symbols) if r]
    by_ind = {}
    for sym, d, m in rows:
        by_ind.setdefault((m.get('valuation') or {}).get('industry'), []).append((sym, d['name']))

    tmp = ROOT / '.build-stocks'
    shutil.rmtree(tmp, ignore_errors=True)
    hub, urls = [], []
    for sym, d, m in rows:
        name, s = d['name'], slug(sym)
        path = f'/stocks/{s}/'
        has_f = m.get('fundamental_score') is not None
        biz, tech = m.get('fundamental_score'), m.get('technical_score') or 0
        verdict_txt = verdict(biz, tech) if has_f else 'Business data is still syncing, so the score reflects the price trend only.'
        facts = stock_facts(d, m)
        ind = (m.get('valuation') or {}).get('industry')
        idx_names = ', '.join(nice_index(i) for i in members[sym] if i not in ('NIFTY 200', 'NIFTY MIDSMALLCAP 400', 'NIFTY MICROCAP 250'))
        title = f'{name} ({sym}) share analysis: is it a good buy? | Trace'
        desc = (f'{name} ({sym}) explained in plain words: business score {biz}/100, price score {tech}/100. '
                if has_f else f'{name} ({sym}) explained in plain words: price score {tech}/100. ') + \
               'Valuation, profit growth, debt and who owns it, updated daily.'
        cards = ''
        if has_f:
            cards += f'<div class="card"><span class="k">Is the company doing well?</span><b>{biz}<small>/100</small></b><span>{biz_word(biz).capitalize()} business</span></div>'
        cards += f'<div class="card"><span class="k">Is the price going up?</span><b>{tech}<small>/100</small></b><span>{chart_word(tech).capitalize()} price trend</span></div>'
        peers = [p for p in by_ind.get(ind, []) if p[0] != sym][:10] if ind else []
        peer_html = ('<section><h2>Other ' + esc(ind) + ' companies</h2><ul class="links">' +
                     ''.join(f'<li><a href="/stocks/{slug(ps)}/">{esc(pn)}</a></li>' for ps, pn in peers) + '</ul></section>') if peers else ''
        body = f'''<article>
<h1>{esc(name)} <span class="sym">{esc(sym)}</span></h1>
<p class="lede">{esc(verdict_txt)}</p>
<div class="cards">{cards}</div>
<section><h2>{esc(name)}, in plain words</h2><ul class="facts">{"".join(f"<li>{esc(f)}</li>" for f in facts)}</ul>
{f'<p class="note">Listed on NSE{f" · {esc(ind)}" if ind else ""}{f" · Part of {esc(idx_names)}" if idx_names else ""}.</p>'}</section>
</article>
{peer_html}'''
        faqs = [(f'Is {name} a good stock to buy?',
                 (f'Trace gives {name} a business score of {biz}/100 ({biz_word(biz)}) and a price score of {tech}/100 '
                  f'({chart_word(tech)}). {verdict_txt} ' if has_f else f'Trace gives {name} a price score of {tech}/100. ') +
                 'This is analysis, not a recommendation. Open Trace for a trade call with entry, stop-loss and target.')]
        v = m.get('valuation') or {}
        if v.get('stock_pe') and v.get('industry_pe'):
            faqs.append((f'Is {name} share overvalued?', facts[1] if len(facts) > 1 and 'P/E' in facts[1] else ''))
        if d.get('high_52w') and d.get('low_52w'):
            faqs.append((f'What is the 52-week high and low of {name}?',
                         f'{name} has traded between {inr(d["low_52w"], 2)} and {inr(d["high_52w"], 2)} over the last 52 weeks.'))
        own = [f for f in facts if f.startswith('Foreign funds')]
        if own:
            faqs.append((f'Who owns {name} shares?', own[0]))
        faqs = [(q, a) for q, a in faqs if a]
        ld = [{'@type': 'Corporation', 'name': name, 'tickerSymbol': f'NSE:{sym}'}]
        write(tmp, s, page(path, title, desc, body, [('Home', '/'), ('Stocks', '/stocks/'), (name, path)], faqs, ld))
        hub.append((name, sym, s, biz, tech))
        urls.append(path)

    hub.sort(key=lambda x: x[0].lower())
    letters = sorted({h[0][0].upper() for h in hub})
    rows_html = ''.join(
        f'<tr><td><a href="/stocks/{s}/">{esc(n)}</a> <span class="sym">{esc(sy)}</span></td>'
        f'<td>{"—" if b is None else b}</td><td>{t}</td></tr>' for n, sy, s, b, t in hub)
    body = f'''<h1>Stock analysis, in plain words</h1>
<p class="lede">{len(hub)} Indian stocks, each answered with two questions: is the company doing well, and is the price going up? Scores out of 100, updated daily.</p>
<p class="az">{" ".join(f'<a href="#l-{l}">{l}</a>' for l in letters)}</p>
<table class="tbl"><thead><tr><th>Company</th><th>Business</th><th>Price</th></tr></thead><tbody>{rows_html}</tbody></table>'''
    first = {}  # anchor the first row of each letter
    for n, sy, s, b, t in hub:
        first.setdefault(n[0].upper(), s)
    for l, s in first.items():
        body = body.replace(f'<tr><td><a href="/stocks/{s}/">', f'<tr id="l-{l}"><td><a href="/stocks/{s}/">', 1)
    write(tmp, '', page('/stocks/', 'Indian stock analysis in plain words: scores for every stock | Trace',
                        f'Plain-language analysis of {len(hub)} NSE stocks: a business score and a price score out of 100 for each, updated daily.',
                        body, [('Home', '/'), ('Stocks', '/stocks/')]))
    ok = swap(tmp, 'stocks', len(rows), len(symbols))
    print(f'stocks: {len(rows)}/{len(symbols)} pages')
    return ['/stocks/'] + urls if ok else None


# ── mutual funds ─────────────────────────────────────────────────────────
def fund_read(score, cagr, sharpe):
    if score >= 70:
        return 'A consistent outperformer with strong risk-adjusted returns.' if sharpe and sharpe > 1 \
            else 'A strong fund in its category. Delivers well across most metrics.'
    if score >= 50:
        if cagr and sharpe and cagr > 0.10 and sharpe < 0.5:
            return 'Middle of the pack. Grows steadily but takes on more risk to do so.'
        return 'Middle of the pack. Grows slowly for the risk it takes.'
    if score >= 30:
        return 'Below average. Underperforms most peers on a risk-adjusted basis.'
    return 'Consistently trails its peers in this category.'


def short_cat(c):
    return re.sub(r'^(Equity|Debt|Hybrid|Other|Solution Oriented) Scheme - ', '', c or '').strip()


def build_funds(limit):
    print('funds: listing')
    funds, pg, total = [], 1, None
    while total is None or len(funds) < total:
        r = get('/mutual-funds/rankings', page=pg, size=100)
        if r is None:
            print('  ! funds: list incomplete, keeping previous pages', file=sys.stderr)
            return None
        if not r.get('funds'):
            break
        funds += r['funds']
        total, pg = r['total'], pg + 1
    picks = [f for f in funds if re.search(r'Direct', f['name'], re.I) and re.search(r'Growth', f['name'], re.I)
             and not re.search(r'IDCW|Dividend', f['name'], re.I)]
    picks = picks[:limit] if limit else picks
    print(f'funds: fetching {len(picks)} of {len(funds)}')
    rows = [(f, d) for f, d in zip(picks, pmap(lambda f: get(f'/mutual-funds/{f["scheme_code"]}'), picks)) if d and d.get('metrics')]

    tmp = ROOT / '.build-mutual-funds'
    shutil.rmtree(tmp, ignore_errors=True)
    seen, built = set(), []
    for f, d in rows:
        sc = d['scheme']
        base = sc.get('scheme_name') or f['name']
        s = slug(base)
        if s in seen:
            s = f'{s}-{sc["scheme_code"]}'
        seen.add(s)
        built.append((f, d, s, base))
    by_cat = {}
    for f, d, s, base in built:
        by_cat.setdefault(short_cat(f['category']), []).append((d['score'], base, s))
    for v in by_cat.values():
        v.sort(reverse=True)

    urls = []
    for f, d, s, base in built:
        m, sc, score = d['metrics'], d['scheme'], d['score']
        cat, house = short_cat(f['category']), sc.get('fund_house', '')
        path = f'/mutual-funds/{s}/'
        cagr, mdd, win, vol, sharpe = m.get('CAGR5y'), m.get('MaxDrawdown'), m.get('RollingWinRate'), m.get('AnnualVolatility'), m.get('SharpeRatio')
        read = fund_read(score, cagr, sharpe)
        cat_n = len(by_cat.get(cat, []))
        rank = next((i + 1 for i, x in enumerate(by_cat.get(cat, [])) if x[2] == s), None)
        facts = []
        if cagr:
            facts.append(f'Growth: ₹10,000 put in five years ago would be about {inr(10000 * (1 + cagr) ** 5)} today, '
                         f'or {pct(cagr * 100)} a year.')
        if win is not None:
            facts.append(f'Consistency: held for any one year, it made money {round(win * 100)} times out of 100.')
        if mdd is not None:
            facts.append(f'Worst drop: at its lowest point, ₹10,000 fell to {inr(10000 * (1 + mdd))}.')
        if vol:
            facts.append(f'Ups and downs: it typically swings about {pct(vol * 100, 0)} up or down in a year.')
        h = [x for x in d.get('holdings') or [] if x.get('pct_nav')]
        if h:
            h.sort(key=lambda x: -x['pct_nav'])
            top = ', '.join(f'{x.get("stock_name") or x["instrument"]} ({pct(x["pct_nav"])})' for x in h[:3])
            sec = {}
            for x in h:
                sec[x.get('sector') or 'Other'] = sec.get(x.get('sector') or 'Other', 0) + x['pct_nav']
            topsec = ', '.join(f'{k} ({pct(v, 0)})' for k, v in sorted(sec.items(), key=lambda kv: -kv[1])[:3])
            facts.append(f'Where your money goes: spread over {len(h)} holdings. Biggest: {top}. Top sectors: {topsec}.')
        if sc.get('latest_nav'):
            facts.append(f'Latest NAV: {inr(sc["latest_nav"], 2)} on {sc.get("latest_nav_date", "")[:10]}.')
        title = f'{base} review: returns, risk and score | Trace'
        desc = f'{base} (Direct Growth) by {house} explained in plain words: score {score}/100, five-year growth, worst drop and holdings. Updated daily.'
        peers = [x for x in by_cat.get(cat, []) if x[2] != s][:10]
        bars = ''.join(f'<div class="bar"><span>{esc(lbl)}</span><i style="--w:{max(0, min(100, val or 0)):.0f}%"></i><em>Beats {val or 0:.0f}%</em></div>'
                       for lbl, val in (('Growth', m.get('PCAGR')), ('Reward for risk', m.get('PSharpe')), ('Steadiness', m.get('PRollingWinRate'))))
        body = f'''<article>
<h1>{esc(base)} <span class="sym">Direct · Growth</span></h1>
<p class="lede">{esc(read)}</p>
<div class="cards"><div class="card"><span class="k">Is it a good fund?</span><b>{score}<small>/100</small></b><span>{f"#{rank} of {cat_n} " + esc(cat) + " funds" if rank else esc(cat)}</span></div>
<div class="card bars">{bars}</div></div>
<section><h2>{esc(base)}, in plain words</h2><ul class="facts">{"".join(f"<li>{esc(x)}</li>" for x in facts)}</ul>
<p class="note">{esc(house)} · {esc(cat)}. Past results don’t promise future ones.</p></section>
</article>
{('<section><h2>Other ' + esc(cat) + ' funds</h2><ul class="links">' + "".join(f'<li><a href="/mutual-funds/{ps}/">{esc(pn)}</a> <span class="sym">{psc}/100</span></li>' for psc, pn, ps in peers) + '</ul></section>') if peers else ''}'''
        faqs = [(f'Is {base} a good fund?', f'Trace scores {base} {score} out of 100, weighing growth, reward for risk and steadiness. {read}'
                 + (f' It ranks #{rank} of {cat_n} {cat} funds Trace tracks.' if rank else ''))]
        if cagr:
            faqs.append((f'What returns has {base} given?', facts[0].replace('Growth: ', '')))
        if mdd is not None:
            faqs.append((f'How risky is {base}?', f'At its worst, ₹10,000 in this fund fell to {inr(10000 * (1 + mdd))}.'
                         + (f' Held for any one year, it made money {round(win * 100)} times out of 100.' if win is not None else '')))
        if h:
            faqs.append((f'What does {base} invest in?', facts[-2 if sc.get('latest_nav') else -1].replace('Where your money goes: ', '').capitalize()))
        write(tmp, s, page(path, title, desc, body, [('Home', '/'), ('Mutual funds', '/mutual-funds/'), (base, path)], faqs))
        urls.append(path)

    sections = ''.join(
        f'<section><h2>{esc(c)} <span class="sym">{len(v)} funds</span></h2><table class="tbl"><tbody>' +
        ''.join(f'<tr><td><a href="/mutual-funds/{s}/">{esc(n)}</a></td><td>{sc}/100</td></tr>' for sc, n, s in v) +
        '</tbody></table></section>' for c, v in sorted(by_cat.items(), key=lambda kv: -len(kv[1])))
    body = f'''<h1>Mutual funds, in plain words</h1>
<p class="lede">{len(built)} direct-plan funds, each with one score out of 100 that weighs growth, reward for risk and steadiness, ranked within its category.</p>
<p class="az">{" · ".join(f'<a href="#c-{slug(c)}">{esc(c)}</a>' for c, v in sorted(by_cat.items(), key=lambda kv: -len(kv[1])))}</p>
{sections}'''
    for c in by_cat:
        body = body.replace(f'<section><h2>{esc(c)} <span', f'<section><h2 id="c-{slug(c)}">{esc(c)} <span', 1)
    write(tmp, '', page('/mutual-funds/', 'Best mutual funds in India, ranked and explained in plain words | Trace',
                        f'{len(built)} Indian mutual funds scored out of 100 and ranked by category, with five-year growth, worst drop and holdings in plain words.',
                        body, [('Home', '/'), ('Mutual funds', '/mutual-funds/')]))
    ok = swap(tmp, 'mutual-funds', len(rows), len(picks))
    print(f'funds: {len(rows)}/{len(picks)} pages')
    return ['/mutual-funds/'] + urls if ok else None


# ── market today ─────────────────────────────────────────────────────────
REG = {'STRONG_BULLISH': 'Good day to buy.', 'MODERATE_TREND': 'Okay to buy. Go steady.', 'CHOPPY': 'Mixed market. Go slow.',
       'BEARISH': 'Better to wait.'}
RISK = {'HIGH': 'Most stocks are rising together. Fine to invest as you planned.', 'MEDIUM': 'Rising, but not everywhere. Buy in parts, not all at once.',
        'LOW': 'Prices are swinging both ways. Keep new buys small.', 'NONE': 'Most stocks are falling. Hold off on new buys.'}


def build_market():
    h, sec = get('/public/home', market='india'), get('/market/sectors', market='india')
    if not h:
        return None
    rg = (h.get('regime') or {})
    call = REG.get(rg.get('regime'), 'No clear call yet.')
    risk = RISK.get(rg.get('risk_level'), 'Not enough data for a call today, so we won’t guess.')
    b = h.get('breadth') or {}
    adv, dec = b.get('advancing', 0), b.get('declining', 0)
    total = adv + dec
    st = h.get('status') or {}
    when = 'Today' if st.get('open') else 'In the last session'
    lead = [nice_index(x['name']) for x in (h.get('sectors') or {}).get('leading', [])]
    lag = [nice_index(x['name']) for x in (h.get('sectors') or {}).get('lagging', [])]
    date_txt = NOW.strftime('%d %B %Y')
    rows = ''
    for x in sorted((sec or {}).get('sectors', []), key=lambda x: -(x.get('breadth') or {}).get('pct_up', 0)):
        br = x.get('breadth') or {}
        rows += (f'<tr><td>{esc(nice_index(x["index_name"]))}</td><td>{br.get("stocks_up", 0)} of {br.get("total_stocks", 0)} up</td>'
                 f'<td class="{"up" if (x.get("performance_1m") or 0) >= 0 else "dn"}">{(x.get("performance_1m") or 0):+.1f}%</td></tr>')
    answer = (f'Trace’s call for {date_txt}: {call} {when}, {adv} of the {total} biggest Indian companies rose. {risk}')
    body = f'''<article>
<p class="k">Trace’s call · {esc(date_txt)}</p>
<h1 class="call">{esc(call)}</h1>
<p class="lede">{esc(risk)}</p>
<div class="cards"><div class="card"><span class="k">Biggest 50 companies</span><b>{adv}<small> of {total}</small></b><span>{"rose" if st.get("open") else "rose last session"}</span></div>
{f'<div class="card"><span class="k">Leading</span><b class="sm">{esc(", ".join(lead))}</b><span>Most companies up</span></div>' if lead else ''}
{f'<div class="card"><span class="k">Lagging</span><b class="sm">{esc(", ".join(lag))}</b><span>Most companies down</span></div>' if lag else ''}</div>
<section><h2>How Trace makes the call</h2><p>Every morning, before the market opens, Trace checks how many of the 50 biggest Indian companies are rising and whether the rise is spread out or narrow. It gives one call: good day to buy, okay to buy, mixed market, or better to wait. Some days it’s “wait”, and we say so.</p></section>
{f'<section><h2>Which industries are rising?</h2><p>More than half of an industry’s companies up means a good day for that industry.</p><table class="tbl"><thead><tr><th>Industry</th><th>Today</th><th>1 month</th></tr></thead><tbody>{rows}</tbody></table></section>' if rows else ''}
</article>'''
    faqs = [('Is today a good day to buy stocks in India?', answer),
            ('Which sectors are leading the Indian stock market today?',
             (f'{", ".join(lead)} are leading, with most of their companies up. ' if lead else '') +
             (f'{", ".join(lag)} are lagging.' if lag else '')),
            ('How does Trace decide whether to buy or wait?',
             'Trace looks at market breadth: how many of the 50 biggest companies are rising, and whether the rise is broad or carried by a few names. Broad rises mean buy steadily; narrow or falling markets mean go slow or wait.')]
    tmp = ROOT / '.build-market-today'
    shutil.rmtree(tmp, ignore_errors=True)
    write(tmp, '', page('/market-today/', f'Is today a good day to buy stocks? Indian market today ({NOW.strftime("%d %b %Y")}) | Trace',
                        f'{answer} Leading and lagging industries, explained in plain words. Updated every day.',
                        body, [('Home', '/'), ('Market today', '/market-today/')], [(q, a) for q, a in faqs if a]))
    swap(tmp, 'market-today', 1, 1)
    print('market-today: built')
    return ['/market-today/']


# ── sitemap ──────────────────────────────────────────────────────────────
def existing(name):
    d = ROOT / name
    return ['/' + str(p.parent.relative_to(ROOT)) + '/' for p in sorted(d.rglob('index.html'))] if d.exists() else []


def write_sitemap(paths):
    pri = lambda p: '1.0' if p == '/' else '0.9' if p.count('/') == 2 else '0.7'
    freq = lambda p: 'daily'
    items = ''.join(f'  <url><loc>{SITE}{p}</loc><lastmod>{TODAY}</lastmod><changefreq>{freq(p)}</changefreq><priority>{pri(p)}</priority></url>\n'
                    for p in paths)
    (ROOT / 'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                      + items + '</urlset>\n')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0, help='cap stocks and funds (for quick local runs)')
    a = ap.parse_args()
    paths = ['/']
    paths += build_market() or existing('market-today')
    paths += build_stocks(a.limit) or existing('stocks')
    paths += build_funds(a.limit) or existing('mutual-funds')
    write_sitemap(paths)
    print(f'sitemap: {len(paths)} urls')


if __name__ == '__main__':
    main()
