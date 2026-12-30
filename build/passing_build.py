"""Build the passing section: https://hoopsmatic.com/lineups/passing/

Who assists whom, from Ramiro Bentes' public play-by-play (every assisted
made field goal since 1996-97, data/passing/, written by passing_update.py).
Unit numbers (net rating, possessions) are Lineup Lab's own duo numbers,
read through lineup_lab_build, so the two sections never disagree.

Pages (canonical on hoopsmatic.com, under docs/passing/):
  /lineups/passing/                         daily dashboard: hottest duos (30 days, season), team ball-sharing 1-30
  /lineups/passing/all-time/                best duos for every season covered
  /lineups/passing/team/<team>/             passing network for the season in progress, a table of the same pairs
  /lineups/passing/duo/<a>-to-<b>/          one pair, both directions, by season, shot mix, spots, record together
  /lineups/passing/p/<name>-<id>/           one player's top targets and feeders
  /lineups/passing/sitemap.xml              only the indexable pages, lastmod moves only when a page changes
  /lineups/passing/og/<name>.jpg            share cards (1200x630)

Indexable: the front page, 30 team pages, the all-time list and the top 300
duo pages (TOP_DUOS_SEASON of this season's leaders plus the all-time leaders
up to INDEX_DUOS). Everything else is noindex and out of the sitemap.

No network access here. Season numbers follow the source: 2027 is 2026-27.
"""
import datetime as dt
import hashlib
import html
import json
import math
import os
import re
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lineup_lab_build as LB  # noqa: E402

ROOT = LB.ROOT
PDATA = os.path.join(ROOT, 'data', 'passing')
OUT = os.path.join(ROOT, 'docs', 'passing')
SITE = LB.SITE + '/passing'
SHORT_URL = 'hoopsmatic.com/lineups/passing'
FIRST_SEASON = 1997
FIRST_SPOTS = 2017       # the source has shot locations from 2016-17 on

DUO_PAGE_CAREER = 150    # a duo page: at least this many assists between them, both ways, all seasons
DUO_PAGE_SEASON = 20     # ... or this many this season
TOP_DUOS_SEASON = 50     # indexable: this season's top 50 duos ...
INDEX_DUOS = 300         # ... plus the all-time leaders, up to 300 duo pages in all
HUB_MIN = 100            # a player hub: assists plus assisted makes, all seasons
NET_NODES = 12           # players in a team's network
NET_MIN_NODES = 8
RECENT_DAYS = 30

esc = html.escape
esa = lambda s: html.escape(str(s), quote=True)  # noqa: E731

# Primary colours for the network (darker shade where the primary is too
# light to read on white).
COLORS = {'ATL': '#C8102E', 'BOS': '#007A33', 'BKN': '#222222', 'CHA': '#1D1160', 'CHI': '#CE1141',
          'CLE': '#860038', 'DAL': '#00538C', 'DEN': '#0E2240', 'DET': '#C8102E', 'GSW': '#1D428A',
          'HOU': '#CE1141', 'IND': '#002D62', 'LAC': '#C8102E', 'LAL': '#552583', 'MEM': '#5D76A9',
          'MIA': '#98002E', 'MIL': '#00471B', 'MIN': '#0C2340', 'NOP': '#0C2340', 'NYK': '#006BB6',
          'OKC': '#007AC1', 'ORL': '#0077C0', 'PHI': '#006BB6', 'PHX': '#1D1160', 'POR': '#C8102E',
          'SAC': '#5A2D81', 'SAS': '#333F48', 'TOR': '#CE1141', 'UTA': '#002B5C', 'WAS': '#002B5C'}

ZONES = ['Rim', 'Mid-range', '3PT']  # 3-pointers always last


def season_label(s):
    return LB.season_label(int(s))


def n0(v):
    return f'{int(round(v)):,}'


def pct(a, b):
    return f'{100 * a / b:.0f}%' if b else '-'


def stable_pick(key, options):
    """The same sentence for the same page every build (so its lastmod only
    moves when its numbers do), but different sentences across pages."""
    h = int(hashlib.sha1(key.encode()).hexdigest(), 16)
    return options[h % len(options)]


# ── data ──────────────────────────────────────────────────────────────────

def load_assists(cur):
    frames = []
    for s in range(FIRST_SEASON, cur + 1):
        p = os.path.join(PDATA, f'assists_{s}.parquet')
        if not os.path.exists(p):
            continue
        a = pd.read_parquet(p)
        if s == cur:
            sp = os.path.join(PDATA, f'shots_{s}.csv')
            if os.path.exists(sp):
                xy = pd.read_csv(sp, dtype={'game_id': str})
                a = a.drop(columns=['x', 'y']).merge(xy, on=['game_id', 'ev'], how='left')
        a['season'] = s
        frames.append(a)
    A = pd.concat(frames, ignore_index=True)
    A['passer'] = A['passer'].astype(str)
    A['scorer'] = A['scorer'].astype(str)
    lo_first = A['passer'].astype(int) < A['scorer'].astype(int)
    A['lo'] = np.where(lo_first, A['passer'], A['scorer'])
    A['hi'] = np.where(lo_first, A['scorer'], A['passer'])
    A['fwd'] = lo_first.astype(int)  # 1: lo assisted hi
    for code in A['team'].unique():
        LB.franchise(code)  # raises on a team code the site does not know
    return A


def pair_table(A, by):
    """Assists between two players, both ways: one row per pair (and the
    groups in by), n_lh = lo to hi, n_hl = hi to lo, n = both."""
    g = A.groupby(by + ['lo', 'hi'], as_index=False).agg(n=('fwd', 'size'), n_lh=('fwd', 'sum'))
    g['n_hl'] = g['n'] - g['n_lh']
    return g


def ball_sharing(A):
    """How evenly a team's assists are spread: 1 / sum of squared shares,
    i.e. the number of players who would hand out the same assists if they
    split them exactly evenly."""
    p = A.groupby(['team', 'passer']).size().rename('ast').reset_index()
    tot = p.groupby('team')['ast'].transform('sum')
    p['sh2'] = (p['ast'] / tot) ** 2
    top = p.sort_values('ast', ascending=False).drop_duplicates('team').set_index('team')
    g = p.groupby('team').agg(ast=('ast', 'sum'), sh2=('sh2', 'sum'))
    g['score'] = 1 / g['sh2']
    g['top'] = top['passer']
    g['top_ast'] = top['ast']
    return g.sort_values(['score', 'ast'], ascending=[False, False])


def games_together(season, targets, names):
    """Record with both on the floor: for each (team, lo, hi) in targets, the
    team's wins and losses in games where they shared the floor at least once
    (Lineup Lab's own lineup rows for that season)."""
    if season == CTX['cur']:
        d = LB.read_current(season, names)
    else:
        d = LB.read_raw(season, names)
    sc = d.groupby(['team', 'game_id'], as_index=False)[['pts', 'opp_pts']].sum()
    sc['w'] = (sc['pts'] > sc['opp_pts']).astype(int)
    u = d[['game_id', 'team', 'lineup']].drop_duplicates()
    ids = np.array([k.split('-') for k in u['lineup']])
    rows = []
    for i, j in LB.PAIRS:
        a, b = ids[:, i], ids[:, j]
        lt = a.astype(int) < b.astype(int)
        rows.append(pd.DataFrame({'game_id': u['game_id'].values, 'team': u['team'].values,
                                  'lo': np.where(lt, a, b), 'hi': np.where(lt, b, a)}))
    pr = pd.concat(rows, ignore_index=True).drop_duplicates()
    t = pd.DataFrame(list(targets), columns=['team', 'lo', 'hi'])
    pr = pr.merge(t, on=['team', 'lo', 'hi']).merge(sc[['team', 'game_id', 'w']], on=['team', 'game_id'])
    g = pr.groupby(['team', 'lo', 'hi'])['w'].agg(['sum', 'size'])
    return {k: (int(v['sum']), int(v['size'] - v['sum'])) for k, v in g.iterrows()}


# ── names, links ──────────────────────────────────────────────────────────

NAMES = {}
HUBS = set()
DUO_PAGES = {}    # (lo, hi) -> (passer, scorer) of the page's url
ROSTER = {}
LINKS = {'teammates': set(), 'h2h': set()}
CTX = {}


def name(pid):
    return NAMES.get(pid, pid)


def pslug(pid):
    s = LB.PSLUG.get(pid)
    return s or f'{LB.ascii_slug(name(pid)) or "player"}-{pid}'


def hub_url(pid):
    return f'{SITE}/p/{pslug(pid)}/'


def player_link_url(pid):
    """His passing hub, or his Lineup Lab page when he has no hub."""
    if pid in HUBS:
        return hub_url(pid)
    return LB.player_url(pid) if pid in LB.PSLUG else None


def plink(pid, text=None):
    u = player_link_url(pid)
    n = esc(text or name(pid))
    return f'<a href="{u}">{n}</a>' if u else n


def short_names(a, b):
    """Last names, or first names for two players who share one (the Morris twins)."""
    la, lb = LB.last_name(name(a)), LB.last_name(name(b))
    if la.split()[0] == lb.split()[0]:
        fa, fb = LB.split_name(name(a))[0], LB.split_name(name(b))[0]
        if fa and fb and fa != fb:
            return fa, fb
        return name(a), name(b)
    return la, lb


def duo_path(lo, hi):
    a, b = DUO_PAGES[(lo, hi)]
    return f'/duo/{pslug(a)}-to-{pslug(b)}/'


def duo_url(lo, hi):
    return SITE + duo_path(lo, hi) if (lo, hi) in DUO_PAGES else None


def mate_link(pid, mate):
    """The teammate's name, linked to the pair's page (his own when they have none)."""
    u = duo_url(*sorted((pid, mate), key=int))
    return f'<a href="{u}">{esc(name(mate))}</a>' if u else plink(mate)


def team_url(code):
    return f'{SITE}/team/{LB.franchise(code)["slug"]}/'


def team_link(code, season, logo=True):
    """The team as it was called that season. The season in progress links to
    its passing page, past seasons to that team-season's Lineup Lab page."""
    nm = LB.team_name(code, int(season))
    u = team_url(code) if int(season) == CTX['cur'] else LB.team_season_url(code, int(season))
    lg = LB.logo(code) if logo else ''
    return f'<a class="tm" href="{u}">{lg}<span>{esc(nm)}</span></a>'


def face(pid, size=40):
    return LB.face(pid, size)


def name_slug(pid):
    return LB.ascii_slug(name(pid))


def teammates_url(pid):
    s = name_slug(pid)
    if s in LINKS['teammates'] and SLUG_COUNT.get(s, 0) == 1:
        return f'https://hoopsmatic.com/teammates/p/{s}.html'
    return None


def h2h_url(a, b):
    sa, sb = name_slug(a), name_slug(b)
    if SLUG_COUNT.get(sa, 0) != 1 or SLUG_COUNT.get(sb, 0) != 1:
        return None
    for k in (f'{sa}-vs-{sb}', f'{sb}-vs-{sa}'):
        if k in LINKS['h2h']:
            return f'https://hoopsmatic.com/head-to-head/{k}/'
    return None


SLUG_COUNT = {}


def trade_him(pid):
    """The small "Trade him?" link for a player on a current NBA roster, as on
    every HoopsMatic player page: Trade Machine with him and his team already
    in, plus the second team fans pick most for him."""
    e = ROSTER.get(pid)
    if not e:
        return ''
    href = f'https://hoopsmatic.com/trade-machine/?p={pid}&amp;t={e[0]},{e[1]}'
    return f'<a class="hm-trade-him" href="{href}" data-hm-th="lineups">Trade him?</a>'


# ── html pieces ───────────────────────────────────────────────────────────

CSS = """
.pnav{flex-wrap:wrap;overflow:visible}
.lnav a,.tablist button,.showall{min-height:44px}
.ssn2 .tm,.pt .tm{min-height:44px}
.dirs .go{margin-left:auto}
.pnav a[aria-current]{background:var(--text);border-color:var(--text);color:#fff}
.lede b{font-weight:700}
.stamp{color:var(--text-secondary)}
ol.prow{list-style:none;display:grid;grid-template-columns:minmax(0,1fr);gap:.45rem}
@media(min-width:760px){ol.prow.two{grid-template-columns:repeat(2,minmax(0,1fr))}}
ol.prow>li{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:.55rem .7rem;min-width:0}
ol.prow.clip>li.x{display:none}
.pr{display:flex;align-items:center;gap:.55rem;min-width:0}
.pr .rk{padding-top:0}
.fc{display:flex;flex-shrink:0}.fc .ph+.ph{margin-left:-10px;box-shadow:0 0 0 2px var(--surface)}
.pt{flex:1;min-width:0;font-size:.84rem;line-height:1.3}
.pt a{font-weight:600}
.pt .sm{display:block;font-size:.72rem;color:var(--text-secondary);font-variant-numeric:tabular-nums}
.big{font-variant-numeric:tabular-nums;font-weight:700;font-size:1.25rem;line-height:1;text-align:right;flex-shrink:0}
.big small{display:block;font-size:.62rem;font-weight:500;color:var(--text-secondary);margin-top:.15rem}
.dirs{display:flex;flex-wrap:wrap;gap:.25rem .9rem;margin-top:.35rem;font-size:.76rem;font-variant-numeric:tabular-nums;color:var(--text-secondary)}
.dirs b{color:var(--text);font-weight:700}
.go{display:inline-flex;align-items:center;min-height:44px;font-size:.78rem;font-weight:600}
table.pt2{width:100%;border-collapse:collapse;background:var(--surface);border:1px solid var(--border);border-radius:12px;overflow:hidden;font-size:.8rem}
table.pt2 th{text-align:left;font-size:.66rem;text-transform:uppercase;letter-spacing:.04em;color:var(--text-secondary);font-weight:700;padding:.35rem .4rem;background:#fafafa}
table.pt2 th.n,table.pt2 td.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
table.pt2 td{padding:.4rem .4rem;border-top:1px solid var(--surface-hover);vertical-align:middle}
table.pt2 td.p{overflow-wrap:anywhere}
table.pt2 th button{all:unset;cursor:pointer;display:inline-flex;align-items:center;min-height:44px;gap:.2rem;color:var(--accent)}
table.pt2 th button:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
table.pt2 th[aria-sort] button::after{content:'';border:4px solid transparent;border-top-color:currentColor;margin-top:4px}
table.pt2 th[aria-sort=ascending] button::after{border-top-color:transparent;border-bottom-color:currentColor;margin-top:-4px}
table.pt2 tr.hl td{background:#f3f0ff}
table.pt2 tr.dim td{opacity:.35}
@media(max-width:420px){table.pt2{font-size:.74rem}table.pt2 th,table.pt2 td{padding-left:.25rem;padding-right:.25rem}}
.rank .score{font-variant-numeric:tabular-nums;font-weight:700;font-size:1.15rem;text-align:right;flex-shrink:0;line-height:1}
.rank .score small{display:block;font-size:.62rem;font-weight:500;color:var(--text-secondary)}
.netwrap{background:var(--surface);border:1px solid var(--border);border-radius:14px;padding:.4rem}
.netwrap svg{display:block;width:100%;height:auto;max-width:520px;margin:0 auto}
.nd{cursor:pointer}.nd:focus{outline:none}.nd:focus-visible .dot{stroke:#FF5CA8;stroke-width:4}
.ed{transition:opacity .15s}
svg[data-sel] .ed{opacity:.07}svg[data-sel] .ed.on{opacity:.95}
svg[data-sel] .nd{opacity:.35}svg[data-sel] .nd.on{opacity:1}
svg[data-sel] .nd.me .dot{stroke:#FF5CA8;stroke-width:4}
.nlab{font-family:'DM Sans',sans-serif;fill:var(--text)}
.nlab .f{font-size:10px;fill:var(--text-secondary)}.nlab .l{font-weight:700}
.netinfo{margin-top:.5rem;background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:.6rem .75rem;font-size:.84rem;min-height:3rem}
.netinfo ul{list-style:none;display:grid;gap:.15rem;margin-top:.3rem;font-size:.8rem;font-variant-numeric:tabular-nums}
.netinfo button{font:inherit;font-size:.78rem;font-weight:600;color:var(--accent);background:none;border:1px solid var(--border);border-radius:999px;padding:0 .9rem;min-height:44px;cursor:pointer;margin-top:.4rem}
.mix{display:flex;height:14px;border-radius:999px;overflow:hidden;margin:.35rem 0 .3rem;background:var(--surface-hover)}
.mix span{display:block;height:100%}
.z0{background:#8B7CFF}.z1{background:#c9c3ff}.z2{background:#FF5CA8}
.cards2{display:grid;grid-template-columns:minmax(0,1fr);gap:.5rem}
@media(min-width:760px){.cards2{grid-template-columns:repeat(2,minmax(0,1fr))}}
.card{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:.65rem .75rem;min-width:0}
.card h3{font-size:.86rem;font-weight:700;margin-bottom:.2rem;line-height:1.3}
.court{display:block;width:100%;max-width:420px;height:auto;margin:.3rem auto 0;background:#fbfbfd;border-radius:10px}
.court .ln{fill:none;stroke:#c7c7cc;stroke-width:2}
.court circle.s{opacity:.6}
.namebk{display:flex;align-items:center;gap:.7rem;margin-bottom:.3rem}
.namebk .hdr{display:flex;align-items:center;gap:.4rem .75rem;flex-wrap:wrap;min-width:0;flex:1}
.namebk h1{font-size:1.2rem;font-weight:700;letter-spacing:-.03em;margin:0}
a.hm-trade-him{position:relative;flex:none;display:inline-flex;align-items:center;box-sizing:border-box;padding:2px 10px;border-radius:8px;
background:#3b82f6;border:1px solid #3b82f6;color:#fff;font-size:.78rem;font-weight:600;line-height:1.4;white-space:nowrap;text-decoration:none}
a.hm-trade-him::after{content:"";position:absolute;left:-4px;right:-4px;top:-12px;bottom:-12px}
a.hm-trade-him:hover{filter:brightness(1.08);color:#fff;text-decoration:none}
.ssn2{list-style:none;display:grid;gap:.4rem}
.ssn2>li{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:.5rem .65rem;min-width:0}
.ssn2 .h{display:flex;justify-content:space-between;align-items:center;gap:.5rem;flex-wrap:wrap;font-size:.84rem}
.ssn2 .h .tm{flex:0 1 auto}
.ssn2 .m{font-size:.76rem;color:var(--text-secondary);font-variant-numeric:tabular-nums;margin-top:.2rem}
.ssn2 .m b{color:var(--text)}.ssn2 .m b.pos,.lede b.pos{color:var(--green)}.ssn2 .m b.neg,.lede b.neg{color:var(--red)}
.lk{display:flex;flex-wrap:wrap;gap:.4rem}
.lk a{display:inline-flex;align-items:center;min-height:44px;border:1px solid var(--border);background:var(--surface);border-radius:999px;padding:0 .9rem;font-size:.8rem;font-weight:600;color:var(--text)}
.lk a:hover{border-color:var(--accent);text-decoration:none}
.share{background:#0d0a22;border-radius:16px;padding:1rem;color:#fff;margin:1.6rem 0 .5rem}
.share h2{font-family:'Poppins','DM Sans',sans-serif;font-size:1rem;margin-bottom:.6rem;color:#fff}
.share img{display:block;width:100%;max-width:440px;height:auto;border-radius:14px;margin:0 auto .8rem;box-shadow:0 18px 50px rgba(0,0,0,.45)}
.share-link{display:flex;gap:8px;max-width:440px;margin:0 auto .7rem}
.share-url{flex:1;min-width:0;background:#0f0f24;border:1px solid #2a2a52;border-radius:10px;color:#cfcff0;font-family:'JetBrains Mono',ui-monospace,monospace;font-size:12px;padding:10px 12px;min-height:44px}
.share-copybtn{flex:0 0 auto;background:linear-gradient(135deg,#8B7CFF,#FF5CA8);color:#fff;border:none;border-radius:10px;padding:0 16px;font:inherit;font-weight:700;font-size:14px;cursor:pointer;min-height:44px}
.share-social{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;max-width:440px;margin:0 auto}
.soc{display:flex;align-items:center;justify-content:center;gap:7px;padding:11px 6px;border-radius:10px;border:none;color:#fff;font:inherit;font-weight:600;font-size:13px;cursor:pointer;min-height:44px;text-decoration:none}
.soc:hover{filter:brightness(1.12);text-decoration:none;color:#fff}
.soc::before{content:"";width:17px;height:17px;flex:0 0 auto;background:currentColor;-webkit-mask-size:contain;mask-size:contain;-webkit-mask-repeat:no-repeat;mask-repeat:no-repeat}
.soc-x{background:#000;border:1px solid #333}.soc-bsky{background:#0a85ff}.soc-fb{background:#1877f2}
.soc-wa{background:#1a9e4b}.soc-reddit{background:#d93a00}.soc-telegram{background:#1f88bf}
.share-msg{font-size:12px;color:#9be7b0;min-height:16px;text-align:center;margin-top:.5rem}
/* the script unhides the phone share button only where the browser can share */
.share [hidden]{display:none}
.share-native{display:block;margin:.7rem auto 0;background:transparent;color:#fff;border:1.5px solid #8B7CFF;border-radius:10px;font:inherit;font-weight:600;font-size:14px;padding:0 18px;min-height:44px;cursor:pointer}
/* duo pages: one compact table, one shot-mix table, inline links, a one-row share bar */
.vh{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.dirs{row-gap:0;margin-top:.1rem;align-items:center}
.dirs a{display:inline-flex;align-items:center;gap:.3em;min-height:44px}
.netinfo li a{display:inline-flex;align-items:center;min-height:44px;min-width:44px;font-weight:600}
.duo .block{margin-bottom:1.1rem}
.duo .lede{margin-bottom:.8rem}.duo .lede b{white-space:nowrap}
.duo h1{line-height:1.25}
.duo .lnav{margin-bottom:.8rem}
.tm.solo{display:inline-flex;min-height:44px;margin:-.5rem 0 .5rem}
.tw{container:tw/inline-size}
table.dt{hyphens:none;width:100%;border-collapse:separate;border-spacing:0;background:var(--surface);border:1px solid var(--border);border-radius:12px;font-size:.8rem;font-variant-numeric:tabular-nums}
.dt th,.dt td{padding:0 .5rem;text-align:right;font-weight:400;white-space:nowrap}
.dt th:first-child{text-align:left}
.dt thead th{padding-top:.4rem;padding-bottom:.4rem;font-size:.68rem;line-height:1.2;font-weight:700;color:var(--text-secondary);vertical-align:bottom;white-space:normal}
.dt tbody th,.dt tbody td{border-top:1px solid var(--surface-hover)}
.dt tbody th a{display:inline-flex;align-items:center;min-height:44px;color:var(--text)}
.dt tbody th a:hover{color:var(--accent)}
.dt .st th{background:#fafafa;white-space:normal}
.dt .st .tm{display:flex;font-weight:700}
.dt .mm{display:none}
.dt.mx tbody th{width:52%;white-space:normal;line-height:1.25;padding-top:.45rem;padding-bottom:.5rem;font-weight:600}
.dt.mx thead th{white-space:nowrap}
@container tw (width < 560px){
.dt.sn .mn{display:none}
.dt.sn .mm{display:block;font-size:.68rem;line-height:1.2;color:var(--text-secondary)}
.dt th,.dt td{padding-left:.3rem;padding-right:.3rem}
.dt th:first-child{padding-left:.55rem}.dt th:last-child,.dt td:last-child,.dt.sn :nth-child(5){padding-right:.55rem}
table.dt{hyphens:manual}table.dt.sn{table-layout:fixed}.dt.sn thead th{font-size:.6rem}
.dt.sn thead th:nth-child(2),.dt.sn thead th:nth-child(3){width:21%}.dt.sn thead th:nth-child(1){width:21%}.dt.sn thead th:nth-child(4){width:17%}.dt.sn thead th:nth-child(5){width:20%}
.dt.mx tbody th{width:44%}}
@container tw (width < 336px){
.dt.sn{font-size:.74rem}
.dt.sn thead th{font-size:.54rem}.dt.sn .mm{font-size:.62rem}
.dt.sn th,.dt.sn td{padding-left:.15rem;padding-right:.15rem}
.dt.sn th:first-child{padding-left:.4rem}.dt.sn :nth-child(5){padding-right:.4rem}
table.dt{table-layout:fixed}
.dt.sn thead th:nth-child(1){width:23%}.dt.sn thead th:nth-child(2),.dt.sn thead th:nth-child(3){width:20%}.dt.sn thead th:nth-child(5){width:20%}.dt.sn thead th:nth-child(4){width:17%}
.dt.mx thead th{font-size:.58rem}.dt.mx i{margin-right:.15rem}
.dt.mx thead th:nth-child(1){width:37%}.dt.mx thead th:nth-child(2){width:17%}.dt.mx thead th:nth-child(3){width:29%}.dt.mx thead th:nth-child(4){width:17%}}
.dt.mx .mix{height:8px;margin:.3rem 0 0}
.dt.mx i{display:inline-block;width:.6rem;height:.6rem;border-radius:3px;margin-right:.25rem}
.courts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.4rem}
.courts .card{padding:.45rem}
.courts h3{font-size:.76rem;margin:0}
.lkt{display:flex;flex-wrap:wrap;align-items:center;gap:0 .9rem;font-size:.8rem}
.lkt b{font-weight:700}
.lkt a{display:inline-flex;align-items:center;min-height:44px;min-width:44px;font-weight:600}
.lkt .g{display:flex;flex-wrap:wrap;align-items:center;gap:0 .9rem}
.share.sharec{padding:.6rem .65rem;margin:1rem 0 .7rem;display:flex;flex-wrap:wrap;align-items:center;gap:.5rem;border-radius:12px}
.sharec h2{margin:0 auto 0 0;font-size:.9rem}
.sharec .share-native{margin:0;font-size:13px;padding:0 12px}
.sharec .share-url{flex:1 0 100%}
.sharec .share-social{display:grid;grid-template-columns:repeat(6,minmax(44px,1fr));gap:.4rem;flex:1 0 100%;max-width:none;margin:0}
.sharec .soc{padding:0}
.sharec .share-msg{flex:1 0 100%;min-height:0;margin:0}
.sharec .share-msg:empty{position:absolute}
@media(max-width:359px){.sharec .share-social{grid-template-columns:repeat(3,minmax(44px,1fr))}}
@media(max-width:759px){.sharec .soc span{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}}
@media(min-width:760px){.sharec .share-social{flex:0 1 auto;order:1;grid-template-columns:repeat(6,auto)}.sharec .soc{padding:0 12px}.sharec .share-msg,.sharec .share-url{order:2}}
"""

# Copyright header and build fingerprint (hoopsmatic-ip-defense 1A/1B).
JS = r"""
/* HoopsMatic passing — © 2026 Jorge Sierra / HoopsMatic.com — https://hoopsmatic.com
   Original work. Unauthorized copying, reproduction, redistribution or
   derivative use of this code, its text, or its design is prohibited.
   build-id: lineups-passing-2026-12 */
(function(){
  var net=document.querySelector('svg.net');
  if(net){
    var info=document.getElementById('netinfo'),tbl=document.getElementById('pairs');
    var nodes=net.querySelectorAll('.nd'),edges=net.querySelectorAll('.ed');
    function clear(){net.removeAttribute('data-sel');nodes.forEach(function(n){n.classList.remove('on','me');n.setAttribute('aria-pressed','false');});
      edges.forEach(function(e){e.classList.remove('on');});
      if(tbl)tbl.querySelectorAll('tbody tr').forEach(function(r){r.classList.remove('hl','dim');});
      show('ni-idle');}
    function show(tid){var t=document.getElementById(tid);info.replaceChildren(t?t.content.cloneNode(true):'');}
    function pick(n){
      var id=n.getAttribute('data-p');
      if(net.getAttribute('data-sel')===id){clear();return;}
      net.setAttribute('data-sel',id);
      var mates={};
      edges.forEach(function(e){var a=e.getAttribute('data-a'),b=e.getAttribute('data-b');var on=a===id||b===id;e.classList.toggle('on',on);if(on)mates[a===id?b:a]=1;});
      nodes.forEach(function(m){var p=m.getAttribute('data-p');m.classList.toggle('on',p===id||!!mates[p]);m.classList.toggle('me',p===id);m.setAttribute('aria-pressed',p===id?'true':'false');});
      if(tbl)tbl.querySelectorAll('tbody tr').forEach(function(r){var on=r.getAttribute('data-a')===id||r.getAttribute('data-b')===id;r.classList.toggle('hl',on);r.classList.toggle('dim',!on);});
      show('ni-'+id);
      var b=info.querySelector('button');if(b)b.addEventListener('click',clear);
    }
    nodes.forEach(function(n){n.addEventListener('click',function(){pick(n);});
      n.addEventListener('keydown',function(e){if(e.key==='Enter'||e.key===' '){e.preventDefault();pick(n);}});});
  }
  document.querySelectorAll('table[data-sort]').forEach(function(t){
    var ths=t.querySelectorAll('th[data-k]'),tb=t.tBodies[0];
    ths.forEach(function(th,ci){var b=th.querySelector('button');if(!b)return;b.addEventListener('click',function(){
      var asc=th.getAttribute('aria-sort')==='descending',col=+th.getAttribute('data-k'),num=th.classList.contains('n');
      ths.forEach(function(h){h.removeAttribute('aria-sort');});th.setAttribute('aria-sort',asc?'ascending':'descending');
      var rows=Array.prototype.slice.call(tb.rows);
      rows.sort(function(x,y){var a=x.cells[col].getAttribute('data-v')||x.cells[col].textContent,b2=y.cells[col].getAttribute('data-v')||y.cells[col].textContent;
        var c=num?(+a)-(+b2):a.localeCompare(b2);return asc?c:-c;});
      rows.forEach(function(r){tb.appendChild(r);});});});
  });
  var sh=document.querySelector('.share');
  if(sh){var url=sh.getAttribute('data-url'),txt=sh.getAttribute('data-text'),msg=sh.querySelector('.share-msg');
    var f=sh.querySelector('.share-url');f.addEventListener('click',function(){f.select();});
    sh.querySelector('.share-copybtn').addEventListener('click',function(){
      if(navigator.clipboard){navigator.clipboard.writeText(txt+'\n'+url).then(function(){msg.textContent='Text + link copied.';},function(){f.hidden=false;f.select();msg.textContent='Copy blocked here. Select the link above.';});}
      else{f.hidden=false;f.select();msg.textContent='Select the link above to copy it.';}});
    var nb=sh.querySelector('.share-native');
    if(nb&&navigator.share){nb.hidden=false;nb.addEventListener('click',function(){navigator.share({title:document.title,text:txt,url:url}).catch(function(){});});}
  }
  var _hmSig="hm-passing-903b0724-t";
})();
"""

SOC = [('x', 'X'), ('bsky', 'Bluesky'), ('fb', 'Facebook'), ('wa', 'WhatsApp'), ('reddit', 'Reddit'), ('telegram', 'Telegram')]


def load_icons():
    """The share icons, the same SVGs as the 73-9 game's share block."""
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'passing_icons.json')
    with open(p) as f:
        return json.load(f)


def social_url(kind, url, text):
    from urllib.parse import quote
    u, t, tu = quote(url, safe=''), quote(text, safe=''), quote(text + ' ' + url, safe='')
    return {'x': f'https://twitter.com/intent/tweet?text={t}&url={u}',
            'bsky': f'https://bsky.app/intent/compose?text={tu}',
            'fb': f'https://www.facebook.com/sharer/sharer.php?u={u}',
            'wa': f'https://wa.me/?text={tu}',
            'reddit': f'https://www.reddit.com/submit?url={u}&title={t}',
            'telegram': f'https://t.me/share/url?url={u}&text={t}'}[kind]


def share_block(url, text, card, compact=False):
    """Inline share block (the 73-9 share style, without the pop-up): the card,
    the link with Copy, six networks, and the phone's own share sheet."""
    soc = ''.join(f'<a class="soc soc-{k}" href="{esa(social_url(k, url, text))}" target="_blank" rel="noopener noreferrer">'
                  f'<span>{lbl}</span></a>' for k, lbl in SOC)
    if compact:
        # duo pages: no preview; the link field only appears if copying is blocked
        return (f'<section class="share sharec" data-url="{esa(url)}" data-text="{esa(text)}"><h2>Share this</h2>'
                f'<button type="button" class="share-copybtn">Copy</button>'
                f'<button type="button" class="share-native" hidden>More apps</button>'
                f'<div class="share-social">{soc}</div>'
                f'<input class="share-url" readonly hidden value="{esa(url)}" aria-label="Link to this page">'
                f'<p class="share-msg" role="status"></p></section>')
    return (f'<section class="share" data-url="{esa(url)}" data-text="{esa(text)}"><h2>Share this</h2>'
            f'<img src="{card}" alt="{esa(text)}" width="1200" height="630" loading="lazy" decoding="async">'
            f'<div class="share-link"><input class="share-url" readonly value="{esa(url)}" aria-label="Link to this page">'
            f'<button type="button" class="share-copybtn">Copy</button></div>'
            f'<div class="share-social">{soc}</div>'
            f'<button type="button" class="share-native" hidden>Share from your phone</button>'
            f'<p class="share-msg" role="status"></p></section>')


def nav(active):
    cur = CTX['cur']
    items = [('Overview', f'{LB.SITE}/', ''), ('This season', f'{LB.SITE}/season/{season_label(cur)}/', ''),
             ('Players', f'{LB.SITE}/players/', ''), ('Duos', f'{LB.SITE}/duos/', ''),
             ('Passing', f'{SITE}/', 'passing'), ('Passing all-time', f'{SITE}/all-time/', 'alltime')]
    return ('<nav class="lnav pnav" aria-label="Lineups sections">' + ''.join(
        f'<a href="{u}"{" aria-current=\"page\"" if k and k == active else ""}>{t}</a>' for t, u, k in items) + '</nav>')


CREDIT = ('Play-by-play from <a href="https://github.com/ramirobentes/nbadatar">Ramiro Bentes</a> '
          '(<a href="https://x.com/NbaInRstats">@NbaInRstats</a>). Regular season only. Shot spots for 2026-27 from '
          '<a href="https://hoopsmatic.com/shot-charts/">HoopsMatic shot charts</a>. '
          'Net rating and minutes together are Lineup Lab\'s own duo numbers.')


ASSETS = {}  # 'css' / 'js' -> versioned URL, set by write_assets()
UNDATED = {}


def asset_text():
    """The section's one stylesheet and one script, shared by every page and
    cached by the browser (Lineup Lab's own styles first, so both sections
    look the same)."""
    v = LB.FONT_V
    fonts = (f"@font-face{{font-family:'DM Sans';src:url({LB.SITE}/fonts/dm-sans-latin.woff2?v={v}) format('woff2');"
             "font-weight:100 1000;font-style:normal;font-display:swap}")
    icons = ''.join(f".soc-{k}::before{{-webkit-mask-image:url('{svg_uri(ICONS[k])}');mask-image:url('{svg_uri(ICONS[k])}')}}"
                    for k, _ in SOC)
    css = fonts + LB.CSS + CSS + icons
    return css, LB.JS + JS


def svg_uri(svg):
    from urllib.parse import quote
    svg = svg.replace('currentColor', '#000').replace('<svg ', '<svg xmlns="http://www.w3.org/2000/svg" ', 1)
    return 'data:image/svg+xml,' + quote(svg, safe=' =:/.-,')


def write_assets():
    css, js = asset_text()
    for kind, text in (('css', css), ('js', js)):
        rel = f'/assets/passing.{kind}'
        write(rel, text, None)
        v = hashlib.sha256(text.encode('utf-8')).hexdigest()[:10]
        ASSETS[kind] = f'{SITE}{rel}?v={v}'
        # the same address with the version its text had before a change of decoration only (LB.undated)
        UNDATED[ASSETS[kind]] = f'{SITE}{rel}?v=' + hashlib.sha256(LB.undated(text).encode('utf-8')).hexdigest()[:10]


def shell(path, title, desc, h1, subtitle, body, card, active=None, noindex=False, head_html=None, trade_js=False, cls=''):
    url = SITE + path
    rob = '<meta name="robots" content="noindex,follow">\n' if noindex else '<meta name="robots" content="max-image-preview:large">\n'
    hdr = head_html if head_html is not None else f'<div class="hdr"><h1>{esc(h1)}</h1></div>'
    th = ('<script src="https://hoopsmatic.com/hoopsmatic-trade-him.js" data-hm-th="lineups" defer></script>\n'
          if trade_js else '')
    sub = f'<p class="subtitle">{subtitle}</p>\n' if subtitle else ''
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esa(desc)}">
{rob}<link rel="canonical" href="{url}">
<link rel="icon" href="https://hoopsmatic.com/favicon.ico" sizes="48x48">
<link rel="icon" href="https://hoopsmatic.com/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="https://hoopsmatic.com/apple-touch-icon.png">
<meta property="og:type" content="website">
<meta property="og:site_name" content="HoopsMatic">
<meta property="og:title" content="{esa(title)}">
<meta property="og:description" content="{esa(desc)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{card}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{esa(h1)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{esa(title)}">
<meta name="twitter:description" content="{esa(desc)}">
<meta name="twitter:image" content="{card}">
<link rel="stylesheet" href="{ASSETS['css']}">
</head>
<body>
<div class="container{' ' + cls if cls else ''}">
{hdr}
{sub}{nav(active)}
{body}
<p class="note">{CREDIT}</p>
<footer class="foot">
<p>Anything wrong? Email us at <a href="mailto:hoopsmatic@hoopsmatic.com">hoopsmatic@hoopsmatic.com</a></p>
<p>For any other inquiry, contact us at <a href="mailto:ads@hoopsmatic.com">ads@hoopsmatic.com</a></p>
</footer>
</div>
<script src="{ASSETS['js']}" defer></script>
{th}</body>
</html>
"""


def block(title, note, inner, anchor=None):
    return LB.block(title, note, inner, anchor)


def show_list(items, show=None, cls='prow'):
    """An <ol> of ready rows; with show, the rest wait behind "Show all"."""
    if not items:
        return '<p class="note empty">Not enough games yet.</p>'
    LB._list_n[0] += 1
    lid = f'list{LB._list_n[0]}'
    lis = ''.join(f'<li class="{"x" if show and i >= show else ""}">{h}</li>' for i, h in enumerate(items))
    btn = (f'<button type="button" class="showall" data-more="{lid}" hidden>Show all {len(items)}</button>'
           if show and len(items) > show else '')
    return f'<ol class="{cls}" id="{lid}">{lis}</ol>{btn}'


def pair_row(i, lo, hi, n_lh, n_hl, sub=''):
    """A duo, both directions: faces first, the higher-volume passer first."""
    a, b, ab, ba = (lo, hi, n_lh, n_hl) if n_lh >= n_hl else (hi, lo, n_hl, n_lh)
    u = duo_url(lo, hi)
    go = f'<a class="go" href="{u}">Duo page</a>' if u else ''
    sa, sb = short_names(a, b)

    def way(p, sp, q, sq, n):
        if u:
            return f'<a href="{u}"><span>{esc(sp)} to {esc(sq)}</span> <b>{n}</b></a>'
        return f'<span>{plink(p, sp)} to {plink(q, sq)} <b>{n}</b></span>'
    return (f'<div class="pr"><span class="rk">{i}</span><span class="fc">{face(a, 36)}{face(b, 36)}</span>'
            f'<span class="pt">{plink(a)} and {plink(b)}<span class="sm">{sub}</span></span>'
            f'<span class="big">{ab + ba}<small>assists</small></span></div>'
            f'<div class="dirs">{way(a, sa, b, sb, ab)}{way(b, sb, a, sa, ba)}{go}</div>')


# ── network ───────────────────────────────────────────────────────────────

def network_svg(code, nodes, ast, edges):
    """nodes: ids in order; ast: id -> assists; edges: list of (a, b, n_ab, n_ba).
    Players around a circle, sized by assists; a line for each pair,
    thicker the more assists between them (both ways)."""
    W, H = 420, 500
    cx, cy, RX, RY = W / 2, H / 2, 92, 178  # a tall ellipse: room for full names on a phone
    col = COLORS.get(LB.franchise(code)['abbr'], '#3b82f6')
    mx = max(ast.values()) or 1
    pos = {}
    k = len(nodes)
    for i, p in enumerate(nodes):
        ang = -math.pi / 2 + 2 * math.pi * i / k
        pos[p] = (cx + RX * math.cos(ang), cy + RY * math.sin(ang), ang)
    emax = max([e[2] + e[3] for e in edges] or [1])
    # the faintest pairs only blur the picture; the table below lists them all
    edges = [e for e in edges if e[2] + e[3] >= max(2, emax * .06)]
    out = []
    for a, b, ab, ba in sorted(edges, key=lambda e: e[2] + e[3]):
        x1, y1, _ = pos[a]
        x2, y2, _ = pos[b]
        mxp, myp = (x1 + x2) / 2, (y1 + y2) / 2
        qx, qy = mxp + (cx - mxp) * .35, myp + (cy - myp) * .35
        f = (ab + ba) / emax
        w = 1 + 13 * f
        op = .15 + .7 * f
        out.append(f'<path class="ed" data-a="{a}" data-b="{b}" d="M{x1:.1f} {y1:.1f}Q{qx:.1f} {qy:.1f} {x2:.1f} {y2:.1f}" '
                   f'fill="none" stroke="{col}" stroke-opacity="{op:.2f}" stroke-width="{w:.1f}" stroke-linecap="round"/>')
    for p in nodes:
        x, y, ang = pos[p]
        r = 7 + 15 * math.sqrt(ast.get(p, 0) / mx)
        first, last = LB.split_name(name(p))
        c = math.cos(ang)
        anchor = 'middle' if abs(c) < .25 else ('start' if c > 0 else 'end')
        if anchor == 'middle':
            lx = x
            ly = y - r - 22 if math.sin(ang) < 0 else y + r + 14
            room = 200
        else:
            lx = x + (r + 6) * (1 if c > 0 else -1)
            ly = y - 5
            room = (W - lx - 4) if c > 0 else (lx - 4)
        fs = min(15.0, room / (0.58 * max(len(last), 1)))
        fs1 = min(12.0, room / (0.55 * max(len(first), 1)))
        lab = (f'<text class="nlab" x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}">'
               f'<tspan class="f" x="{lx:.1f}" style="font-size:{fs1:.1f}px">{esc(first)}</tspan>'
               f'<tspan class="l" x="{lx:.1f}" dy="15" style="font-size:{fs:.1f}px">{esc(last)}</tspan></text>')
        out.append(f'<g class="nd" data-p="{p}" tabindex="0" role="button" aria-pressed="false" '
                   f'aria-label="{esa(name(p))}, {ast.get(p, 0)} assists. Show his connections">'
                   f'<circle cx="{x:.1f}" cy="{y:.1f}" r="30" fill="transparent"/>'
                   f'<circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{col}" stroke="#fff" stroke-width="2"/>'
                   f'{lab}</g>')
    return (f'<svg class="net" viewBox="0 0 {W} {H}" role="group" aria-label="Passing network">'
            + ''.join(out) + '</svg>')


# ── shot chart ────────────────────────────────────────────────────────────

COURT = ('<g class="ln"><path d="M-250 -47.5H250"/><rect x="-80" y="-47.5" width="160" height="190"/>'
         '<circle cx="0" cy="142.5" r="60"/><circle cx="0" cy="0" r="7.5"/><path d="M-30 -7.5H30"/>'
         '<path d="M-40 0A40 40 0 0 0 40 0"/><path d="M-220 -47.5V89.5A237.5 237.5 0 0 0 220 89.5V-47.5"/></g>')


def court_svg(pts, color, label):
    """Half court, the rim at the top, each assisted make a dot where it was
    taken (tenths of a foot; the left corner is on the left)."""
    dots = ''.join(f'<circle class="s" cx="{x}" cy="{y}" r="6" fill="{color}"/>'
                   for x, y in pts if -250 <= x <= 250 and y <= 320)
    return (f'<svg class="court" viewBox="-252 -55 504 380" role="img" aria-label="{esa(label)}">'
            f'{COURT}{dots}</svg>')


# ── pages ─────────────────────────────────────────────────────────────────

CARDS = {}   # file name -> spec, rendered after the pages


def card(name_, spec):
    """The share card's URL; its ?v= is a hash of what the card shows, so it
    changes only when the picture does."""
    import passing_cards
    CARDS[name_] = spec
    return f'{SITE}/og/{name_}.jpg?v={passing_cards.version(spec)}'


FRONT = {'kind': 'front'}


def page_index(ctx):
    cur, end = ctx['cur'], ctx['end']
    P = ctx['pairs_ts']
    seasonP = P[P['season'] == cur].groupby(['lo', 'hi'], as_index=False)[['n', 'n_lh', 'n_hl']].sum()
    seasonP = seasonP.sort_values(['n', 'lo'], ascending=[False, True])
    team_of = P[P['season'] == cur].sort_values('n').drop_duplicates(['lo', 'hi'], keep='last').set_index(['lo', 'hi'])['team']
    R = ctx['recent']
    recP = pair_table(R, []).sort_values(['n', 'lo'], ascending=[False, True])

    def rows_for(df, n=10):
        items = []
        for i, r in enumerate(df.head(n).itertuples(), 1):
            code = team_of.get((r.lo, r.hi))
            sub = f'<a href="{team_url(code)}">{esc(LB.team_name(code, cur))}</a>' if code else ''
            items.append(pair_row(i, r.lo, r.hi, r.n_lh, r.n_hl, sub))
        return show_list(items, cls='prow two')
    # last game night
    last = ctx['A_cur'][ctx['A_cur']['date'] == end]
    ln = last.groupby(['passer', 'scorer', 'team']).size().rename('n').reset_index().sort_values(['n', 'passer'], ascending=[False, True]).head(5)
    night = []
    for i, r in enumerate(ln.itertuples(), 1):
        night.append(f'<div class="pr"><span class="rk">{i}</span><span class="fc">{face(r.passer, 36)}{face(r.scorer, 36)}</span>'
                     f'<span class="pt">{plink(r.passer)} to {plink(r.scorer)}<span class="sm"><a href="{team_url(r.team)}">{esc(LB.team_name(r.team, cur))}</a></span></span>'
                     f'<span class="big">{r.n}<small>assists</small></span></div>')
    # ball sharing
    BS = ctx['share_cur']
    BS30 = ball_sharing(R)
    rk30 = {t: i for i, t in enumerate(BS30.index, 1)}
    share_rows = []
    for i, (code, r) in enumerate(BS.iterrows(), 1):
        top_share = r['top_ast'] / r['ast']
        s30 = BS30['score'].get(code)
        extra = f' · last 30 days {s30:.1f} (No. {rk30[code]})' if s30 is not None and not np.isnan(s30) else ''
        share_rows.append(
            f'<div class="pr rank"><span class="rk">{i}</span>{LB.logo(code, 28)}'
            f'<span class="pt"><a href="{team_url(code)}">{esc(LB.team_name(code, cur))}</a>'
            f'<span class="sm">{n0(r["ast"])} assists · top passer {esc(name(r["top"]))} {pct(r["top_ast"], r["ast"])}{extra}</span></span>'
            f'<span class="score">{r["score"]:.1f}<small>players</small></span></div>')
    best, worst = BS.index[0], BS.index[-1]
    lead = seasonP.iloc[0] if len(seasonP) else None
    lede = []
    if lead is not None:
        a, b = (lead.lo, lead.hi) if lead.n_lh >= lead.n_hl else (lead.hi, lead.lo)
        lede.append(f'{esc(name(a))} and {esc(name(b))} have set each other up {int(lead.n)} times this season, more than any other pair.')
    lede.append(f'The {esc(LB.team_name(best, cur))} spread the ball the widest; the {esc(LB.team_name(worst, cur))} lean the most on one passer.')
    teams = ''.join(f'<li><a href="{SITE}/team/{t["slug"]}/">{LB.logo(t["abbr"], 24)}<span>{esc(t["name"])}</span></a></li>'
                    for t in sorted(LB.TEAMS.values(), key=lambda t: t['name']))
    hdate = LB.ap_date(end)
    body = [f'<p class="lede">{" ".join(lede)}</p>',
            block('Hottest passing duos, last 30 days',
                  f'Assists both ways between two teammates, {LB.ap_day(ctx["start"])} to {LB.ap_day(end)}. The bigger number goes first.',
                  rows_for(recP), 'hot'),
            block(f'Best passing duos, {season_label(cur)} season', 'Assists both ways, the whole season so far.', rows_for(seasonP), 'season'),
            block(f'Game night, {hdate}', 'The most assists from one player to the same teammate on the latest game night.',
                  show_list(night), 'night'),
            block('Ball sharing, team by team',
                  'The score is how many players a team\'s assists are spread across: if five players handed out exactly the same number, '
                  'the team would score 5.0. Higher means the ball moves through more hands.',
                  show_list(share_rows, show=10), 'sharing'),
            block('Team passing networks', 'Who passes to whom on every team, this season.', f'<ul class="teams">{"".join(teams)}</ul>', 'teams'),
            block('All-time', None, f'<div class="lk"><a href="{SITE}/all-time/">Best passing duos since 1996-97</a></div>'),
            share_block(SITE + '/', 'Which NBA teammates set each other up the most? Updated after every game night.', card('passing', FRONT))]
    sub = (f'Who assists whom in the NBA, from every assisted basket of the {season_label(cur)} regular season. '
           f'<span class="stamp">Games through {hdate}.</span>')
    return shell('/', 'NBA Passing Duos: Who Assists Whom, Updated Daily | HoopsMatic',
                 f'The NBA teammates who assist each other the most, last 30 days and the {season_label(cur)} season, and how widely every team shares the ball.',
                 'NBA passing duos', sub, '\n'.join(body), card('passing', FRONT), active='passing')


def page_team(ctx, slug):
    t = LB.SLUG_TEAM[slug]
    code, cur = t['abbr'], ctx['cur']
    A = ctx['A_cur']
    T = A[A['team'] == code]
    nm = LB.team_name(code, cur)
    body = []
    if len(T) == 0:
        body.append('<p class="note empty">No games yet this season.</p>')
        nodes, edges, ast = [], [], {}
    else:
        ast = T.groupby('passer').size().to_dict()
        rec = T.groupby('scorer').size().to_dict()
        players = set(ast) | set(rec)
        inv = sorted(players, key=lambda p: (-(ast.get(p, 0) + rec.get(p, 0)), int(p)))
        nodes = inv[:NET_NODES]
        P = pair_table(T, [])
        edges = [(r.lo, r.hi, r.n_lh, r.n_hl) for r in P.itertuples() if r.lo in nodes and r.hi in nodes]
        # order around the circle: biggest passer at the top, then by volume
        nodes = sorted(nodes, key=lambda p: (-ast.get(p, 0), int(p)))
        idle = '<b>Tap a player</b> to see who he passes to and who passes to him. The table below has every pair.'
        tpl = []
        for p in nodes:
            mates = []
            for a, b, ab, ba in edges:
                if p in (a, b):
                    o = b if p == a else a
                    to_, fr = (ab, ba) if p == a else (ba, ab)
                    mates.append((to_ + fr, o, to_, fr))
            mates.sort(key=lambda m: (-m[0], int(m[1])))
            lis = ''.join(f'<li>{mate_link(p, o)}: {to_} to him, {fr} from him</li>' for _, o, to_, fr in mates[:8])
            tpl.append(f'<template id="ni-{p}"><b>{plink(p)}</b>: {ast.get(p, 0)} assists, '
                       f'{rec.get(p, 0)} baskets assisted by teammates.<ul>{lis}</ul>'
                       f'<button type="button">Show everyone</button></template>')
        body.append(block(f'Passing network, {season_label(cur)}',
                          'Each circle is a player, bigger for more assists. Each line joins two players, thicker for more assists between them, both ways.',
                          f'<div class="netwrap">{network_svg(code, nodes, ast, edges)}</div>'
                          f'<div class="netinfo" id="netinfo" aria-live="polite">{idle}</div><template id="ni-idle">{idle}</template>{"".join(tpl)}',
                          'network'))
        rows_ = []
        for r in P.sort_values(['n', 'lo'], ascending=[False, True]).itertuples():
            a, b, ab, ba = (r.lo, r.hi, r.n_lh, r.n_hl) if r.n_lh >= r.n_hl else (r.hi, r.lo, r.n_hl, r.n_lh)
            u = duo_url(r.lo, r.hi)
            tot = f'<a href="{u}">{r.n}</a>' if u else str(r.n)
            rows_.append(f'<tr data-a="{a}" data-b="{b}"><td class="p" data-v="{esa(name(a))}">{plink(a)}</td>'
                         f'<td class="p" data-v="{esa(name(b))}">{plink(b)}</td>'
                         f'<td class="n" data-v="{ab}">{ab}</td><td class="n" data-v="{ba}">{ba}</td><td class="n" data-v="{r.n}">{tot}</td></tr>')
        hdr = ('<thead><tr><th data-k="0" scope="col"><button type="button">Player</button></th>'
               '<th data-k="1" scope="col"><button type="button">Teammate</button></th>'
               '<th class="n" data-k="2" scope="col"><button type="button">To him</button></th>'
               '<th class="n" data-k="3" scope="col"><button type="button">Back</button></th>'
               '<th class="n" data-k="4" scope="col" aria-sort="descending"><button type="button">Both</button></th></tr></thead>')
        body.append(block('Every pair', '"To him": assists from the player to the teammate. "Back": the other way. Tap a heading to sort.',
                          f'<table class="pt2" id="pairs" data-sort>{hdr}<tbody>{"".join(rows_)}</tbody></table>', 'pairs'))
        tops = sorted(ast.items(), key=lambda kv: (-kv[1], int(kv[0])))[:8]
        tl = [f'<div class="pr"><span class="rk">{i}</span>{face(p, 36)}<span class="pt">{plink(p)}'
              f'<span class="sm">{pct(n, sum(ast.values()))} of the team\'s assists</span></span><span class="big">{n}<small>assists</small></span></div>'
              for i, (p, n) in enumerate(tops, 1)]
        body.append(block('Top passers', None, show_list(tl, cls='prow two')))
    # season by season, as the franchise was called that year
    hist = ctx['share_hist']
    fr_codes = {c for c in ctx['team_codes'] if LB.franchise(c)['slug'] == slug}
    items = []
    PT = ctx['pairs_ts']
    for s in sorted(hist.keys(), reverse=True):
        h = hist[s]
        for c in sorted(fr_codes & set(h.index)):
            r = h.loc[c]
            rk = list(h.index).index(c) + 1
            tp = PT[(PT['season'] == s) & (PT['team'] == c)].sort_values(['n', 'lo'], ascending=[False, True]).head(1)
            duo = ''
            if len(tp):
                q = tp.iloc[0]
                a, b, ab, ba = (q.lo, q.hi, q.n_lh, q.n_hl) if q.n_lh >= q.n_hl else (q.hi, q.lo, q.n_hl, q.n_lh)
                u = duo_url(q.lo, q.hi)
                dl = f' (<a href="{u}">duo page</a>)' if u else ''
                duo = f'<br>Top duo: {plink(a)} and {plink(b)}, <b>{ab}</b> and <b>{ba}</b>{dl}'
            items.append(f'<li><div class="h"><span class="nw">{season_label(s)}</span>{team_link(c, s)}</div>'
                         f'<p class="m">Ball sharing <b>{r["score"]:.1f}</b> (No. {rk} of {len(h)}) · {n0(r["ast"])} assists · '
                         f'top passer {plink(r["top"])} {pct(r["top_ast"], r["ast"])}{duo}</p></li>')
    body.append(block('Season by season', 'Every season since 1996-97, with the team\'s name that year. Ball-sharing rank among that season\'s teams.',
                      '<ol class="ssn2">' + ''.join(items) + '</ol>', 'history'))
    body.append(block('More', None, f'<div class="lk"><a href="{LB.SITE}/{slug}/">{esc(t["name"])} lineups</a>'
                                    f'<a href="{LB.team_season_url(code, cur)}">{season_label(cur)} lineups and duos</a>'
                                    f'<a href="{SITE}/">All teams\' ball sharing</a></div>'))
    body.append(share_block(SITE + f'/team/{slug}/', f'Who passes to whom on the {nm}, {season_label(cur)}.', card(f'team-{slug}', {'kind': 'team', 'code': code, 'name': nm})))
    lead = ''
    if nodes:
        p0 = nodes[0]
        lead = f' {esc(name(p0))} leads them with {ast.get(p0, 0)} assists.'
    sub = f'Who passes to whom on the {esc(nm)} this season, games through {LB.ap_date(ctx["end"])}.{lead}'
    return shell(f'/team/{slug}/', f'{nm} Passing Network {season_label(cur)}: Who Assists Whom | HoopsMatic',
                 f'The {nm} passing network for {season_label(cur)}: every assist between teammates, the top duos and how the team shares the ball since 1996-97.',
                 f'{nm} passing network', sub, '\n'.join(body), card(f'team-{slug}', {'kind': 'team', 'code': code, 'name': nm}), active=None), len(nodes)


def whole_pcts(z):
    """Whole percentages that always add up to 100 (largest remainder). A zone
    with any baskets shows at least 1%, taken from the biggest one."""
    tot = sum(z)
    if not tot:
        return [0] * len(z)
    # integer arithmetic, so ties never depend on floating point
    out = [100 * v // tot for v in z]
    by_rest = sorted(range(len(z)), key=lambda i: (-(100 * z[i] % tot), i))
    for i in by_rest[:100 - sum(out)]:
        out[i] += 1
    for i, v in enumerate(z):
        if v and not out[i]:
            out[i] = 1
            out[out.index(max(out))] -= 1
    return out


def mix_row(label, z):
    """One direction of the shot mix: a bar under its name, then the shares."""
    if not sum(z):
        return f'<tr><th scope="row">{label}</th>' + '<td>-</td>' * len(z) + '</tr>'
    ps = whole_pcts(z)
    segs = ''.join(f'<span class="z{i}" style="width:{v}%"></span>' for i, v in enumerate(ps))
    return (f'<tr><th scope="row">{label}<div class="mix" aria-hidden="true">{segs}</div></th>'
            + ''.join(f'<td>{v}%</td>' for v in ps) + '</tr>')


def times(n):
    return f'{n:,} time' + ('' if n == 1 else 's')


def baskets(n):
    return f'{n:,} basket' + ('' if n == 1 else 's')


DUO_LEDES = [
    '{a} assisted {b} {ab_t} {span}, and {sb} returned the favor {ba_t}.',
    '{a} set up {b} for {ab_b} {span}. Going the other way: {ba}.',
    '{ab} assists from {a} to {b} {span}, and {ba} back the other way.',
    '{a} found {b} for {ab_b} {span}; {sb} found {sa} {ba_t}.',
]


def soft(last):
    """A long last name with a soft hyphen in the middle: the tables may break
    it there on the narrowest phones only (hyphens:manual in the css)."""
    return ' '.join(esc(w[:len(w) // 2]) + '&shy;' + esc(w[len(w) // 2:]) if len(w) > 8 and '-' not in w else esc(w)
                    for w in last.split())


def duo_header_faces(a, b):
    """The two portraits, with the players' names as alt text. They are at the
    top of the page, so they load right away."""
    out = ''
    for p in (a, b):
        out += face(p, 48).replace('alt=""', f'alt="{esa(name(p))}"').replace(' loading="lazy"', '')
    return f'<span class="fc">{out}</span>'


def page_duo(ctx, lo, hi):
    a, b = DUO_PAGES[(lo, hi)]
    A = ctx['A']
    D = A.iloc[ctx['by_pair'][(lo, hi)]]
    ab_mask = D['passer'] == a
    ab, ba = int(ab_mask.sum()), int((~ab_mask).sum())
    first, last = int(D['season'].min()), int(D['season'].max())
    na, nb = name(a), name(b)
    sa, sb = short_names(a, b)
    a_b, b_a = f'{esc(sa)} to {esc(sb)}', f'{esc(sb)} to {esc(sa)}'
    a_b_t, b_a_t = f'{soft(sa)} to {soft(sb)}', f'{soft(sb)} to {soft(sa)}'
    key = f'{a}-{b}'
    yrs = season_label(first) if first == last else f'{season_label(first)} to {season_label(last)}'
    indexed = (lo, hi) in ctx['indexed_duos']
    # own card for the indexable duos only; the rest share the section card
    cu = (card(f'duo-{a}-{b}', {'kind': 'duo', 'a': a, 'b': b, 'na': na, 'nb': nb, 'span': yrs})
          if indexed else card('passing', FRONT))
    per = (D.assign(d=np.where(ab_mask, 'ab', 'ba')).groupby(['season', 'team', 'd']).size().unstack(fill_value=0)
             .reindex(columns=['ab', 'ba'], fill_value=0).reset_index())
    # newest first; two teams in one season go by date, so a mid-season trade
    # never splits a stint
    per['until'] = [D.loc[(D['season'] == r.season) & (D['team'] == r.team), 'date'].max() for r in per.itertuples()]
    per = per.sort_values(['season', 'until', 'team'], ascending=[False, False, True])
    duos = ctx['duo_ix']
    rec = ctx['records']

    # the summary: assists each way, record, net rating, minutes
    lede = stable_pick(key, DUO_LEDES).format(
        a=esc(na), b=esc(nb), sa=esc(sa), sb=esc(sb), ab=f'<b>{ab:,}</b>', ba=f'<b>{ba:,}</b>',
        ab_t=f'<b>{times(ab)}</b>', ba_t=f'<b>{times(ba)}</b>', ab_b=f'<b>{baskets(ab)}</b>',
        span=f'in {yrs}' if first == last else f'from {yrs}')
    keys = [(int(r.season), r.team, lo, hi) for r in per.itertuples()]
    W = sum(rec.get(k, (0, 0))[0] for k in keys)
    L_ = sum(rec.get(k, (0, 0))[1] for k in keys)
    rows_dn = [duos[k] for k in keys if k in duos]
    poss, pts, opp_poss, opp_pts, secs = (sum(x[c] for x in rows_dn) for c in ('poss', 'pts', 'opp_poss', 'opp_pts', 'secs'))
    summ = []
    if W + L_:
        summ.append(f'{"are" if last == ctx["cur"] else "went"} <b>{W}-{L_}</b>')
    if poss > 0 and opp_poss > 0:
        t, cls = LB.fmt_net(pts / poss * 100 - opp_pts / opp_poss * 100)
        summ.append(f'{"with" if summ else "had"} a net rating of <b class="{cls}">{t}</b> in <b>{n0(secs / 60)}</b> minutes')
    if summ:
        lede += f' Together they {" ".join(summ)}.'

    # season by season: the team opens each stint, its seasons follow
    body_rows = []
    best = None
    stint = None
    for r in per.itertuples():
        s, c = int(r.season), r.team
        if best is None or r.ab + r.ba > best[0]:
            best = (r.ab + r.ba, s, c)
        nm = LB.team_name(c, s)
        if nm != stint:
            stint = nm
            body_rows.append(f'<tr class="st"><th colspan="6" scope="colgroup">{team_link(c, s)}</th></tr>')
        w, l = rec.get((s, c, lo, hi), (0, 0))
        dn = duos.get((s, c, lo, hi))
        net = mins = '-'
        small = ''
        if dn is not None and dn['poss'] > 0:
            t, cls = LB.fmt_net(dn['net'])
            mins = n0(dn['secs'] / 60)
            net = f'<b class="{cls}">{t}</b>'
            small = f'<span class="mm">{mins} min</span>'
        body_rows.append(f'<tr><th scope="row"><a href="{LB.team_season_url(c, s)}">{season_label(s)}</a></th>'
                         f'<td>{r.ab}</td><td>{r.ba}</td><td>{f"{w}-{l}" if w + l else "-"}</td>'
                         f'<td>{net}{small}</td><td class="mn">{mins}</td></tr>')
    if len(per) > 1:
        seasons = block('Season by season', 'Record, net rating and minutes with both on the floor.',
                        '<div class="tw"><table class="dt sn"><thead><tr><th scope="col">Season</th>'
                        f'<th scope="col">{a_b_t}</th><th scope="col">{b_a_t}</th><th scope="col">Record</th>'
                        '<th scope="col">Net</th><th scope="col" class="mn">Min</th></tr></thead>'
                        f'<tbody>{"".join(body_rows)}</tbody></table></div>', 'seasons')
    else:
        # one season with one team: the summary already has every number
        seasons = team_link(best[2], best[1]).replace('class="tm"', 'class="tm solo"')

    z_ab = [int(((D['zone'] == i) & ab_mask).sum()) for i in range(3)]
    z_ba = [int(((D['zone'] == i) & ~ab_mask).sum()) for i in range(3)]
    mix = ('<div class="tw"><table class="dt mx"><thead><tr><th scope="col">Assists</th>'
           + ''.join(f'<th scope="col"><i class="z{i}"></i>{t}</th>' for i, t in enumerate(ZONES))
           + f'</tr></thead><tbody>{mix_row(a_b_t, z_ab)}{mix_row(b_a_t, z_ba)}</tbody></table></div>')
    S = D[D['x'].notna() & D['y'].notna()]
    charts = ''
    if len(S):
        s_ab = S[S['passer'] == a]
        s_ba = S[S['passer'] == b]
        fs = max(int(S['season'].min()), FIRST_SPOTS)
        # a count only when some baskets have no spot; otherwise it repeats the summary
        cnt = lambda n, tot: f' ({n:,})' if n != tot else ''  # noqa: E731
        since = f', {season_label(fs)} on (no spots before that)' if first < fs else ''
        charts = block('Where the assisted shots came from',
                       f'Each dot is an assisted basket{since}. The rim is at the top.',
                       f'<div class="courts"><div class="card"><h3>{a_b}{cnt(len(s_ab), ab)}</h3>'
                       f'{court_svg(zip(s_ab["x"].astype(int), s_ab["y"].astype(int)), "#6d5dfc", f"Shots {nb} made off passes from {na}")}</div>'
                       f'<div class="card"><h3>{b_a}{cnt(len(s_ba), ba)}</h3>'
                       f'{court_svg(zip(s_ba["x"].astype(int), s_ba["y"].astype(int)), "#e0338a", f"Shots {na} made off passes from {nb}")}</div></div>',
                       'chart')

    # one group of links per player, then the pair's own
    groups = []
    for p, sp in ((a, sa), (b, sb)):
        ls = [('passing', hub_url(p) if p in HUBS else None), ('Teammates Score', teammates_url(p)),
              ('lineups', LB.player_url(p) if p in LB.PSLUG else None)]
        # the full name stays in each link for screen readers and search engines
        ls = ''.join(f'<a href="{u}"><span class="vh">{esc(name(p))}&nbsp;</span>{t}</a>' for t, u in ls if u)
        if ls:
            groups.append(f'<span class="g"><b>{esc(sp)}</b>{ls}</span>')
    hh = h2h_url(a, b)
    if hh:
        groups.append(f'<a href="{hh}">{esc(sa)} vs. {esc(sb)} head-to-head</a>')
    groups.append(f'<a href="{LB.team_season_url(best[2], best[1])}">{season_label(best[1])} {esc(LB.team_name(best[2], best[1]))} lineups</a>')
    head = (f'<div class="namebk">{duo_header_faces(a, b)}'
            f'<div class="hdr"><h1>{esc(na)} to {esc(nb)} assists</h1></div></div>')
    body = [f'<p class="lede">{lede}</p>', seasons,
            block('What kind of shots', 'Share of the assisted baskets. Rim is within four feet.', mix, 'mix'),
            charts,
            block('More on these two', None, f'<div class="lkt">{"".join(groups)}</div>'),
            share_block(SITE + duo_path(lo, hi), f'{na} to {nb}: {ab} assists. {nb} to {na}: {ba}.', cu, compact=True)]
    return shell(duo_path(lo, hi), f'{na} to {nb} assists | HoopsMatic',
                 f'{na} has assisted {nb} {ab} times and {nb} has assisted {na} {ba} times ({yrs}): by season, shot mix, where the shots came from and their record together.',
                 f'{na} to {nb} assists', '', '\n'.join(x for x in body if x), cu,
                 noindex=not indexed, head_html=head, cls='duo'), indexed


def reverse_stub(ctx, lo, hi):
    """The other direction's address sends readers to the pair's one page
    (noindex, out of the sitemap)."""
    a, b = DUO_PAGES[(lo, hi)]
    path = f'/duo/{pslug(b)}-to-{pslug(a)}/'
    u = SITE + duo_path(lo, hi)
    t = f'{name(b)} to {name(a)} assists | HoopsMatic'
    h = (f'<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
         f'<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>{esc(t)}</title>\n'
         f'<meta name="robots" content="noindex,follow">\n<link rel="canonical" href="{SITE}{path}">\n'
         f'<meta property="og:url" content="{SITE}{path}">\n<meta http-equiv="refresh" content="0; url={u}">\n'
         f'<link rel="stylesheet" href="{ASSETS["css"]}">\n</head>\n<body>\n<div class="container">\n'
         f'<div class="hdr"><h1>{esc(name(b))} to {esc(name(a))} assists</h1></div>\n'
         f'<p class="subtitle">Both directions are on one page: <a href="{u}">{esc(name(a))} and {esc(name(b))}</a>.</p>\n'
         f'<footer class="foot">\n<p>Anything wrong? Email us at <a href="mailto:hoopsmatic@hoopsmatic.com">hoopsmatic@hoopsmatic.com</a></p>\n'
         f'<p>For any other inquiry, contact us at <a href="mailto:ads@hoopsmatic.com">ads@hoopsmatic.com</a></p>\n</footer>\n</div>\n</body>\n</html>\n')
    return path, h


def page_hub(ctx, pid):
    A = ctx['A']
    cur = ctx['cur']
    nm = name(pid)
    e = np.array([], dtype=int)
    gave = A.iloc[ctx['by_passer'].get(pid, e)]
    got = A.iloc[ctx['by_scorer'].get(pid, e)]
    seasons = sorted(set(gave['season']) | set(got['season']))
    first, last = seasons[0], seasons[-1]
    yrs = season_label(first) if first == last else f'{season_label(first)} to {season_label(last)}'

    def top_list(df, col, other, n=10, verb='to'):
        g = df.groupby(col).agg(n=('season', 'size'), f=('season', 'min'), l=('season', 'max')).reset_index()
        g = g.sort_values(['n', col], ascending=[False, True]).head(n)
        out = []
        for i, r in enumerate(g.itertuples(), 1):
            o = getattr(r, col)
            lo_, hi_ = (pid, o) if int(pid) < int(o) else (o, pid)
            u = duo_url(lo_, hi_)
            sp = season_label(r.f) if r.f == r.l else f'{season_label(r.f)} to {season_label(r.l)}'
            go = f' · <a href="{u}">duo page</a>' if u else ''
            out.append(f'<div class="pr"><span class="rk">{i}</span>{face(o, 36)}<span class="pt">{plink(o)}'
                       f'<span class="sm">{sp}{go}</span></span><span class="big">{r.n}<small>{verb}</small></span></div>')
        return out
    ta = top_list(gave, 'scorer', 'passer', verb='assists')
    tf = top_list(got, 'passer', 'scorer', verb='assists')
    panels = [('Top targets', f'The teammates {esc(nm)} assisted most, {yrs}.', show_list(ta, show=5, cls='prow two')),
              ('Top feeders', f'The teammates who assisted {esc(nm)} most, {yrs}.', show_list(tf, show=5, cls='prow two'))]
    if cur in seasons:
        g_c, r_c = gave[gave['season'] == cur], got[got['season'] == cur]
        panels.append((f'{season_label(cur)} season', f'This season only: targets, then feeders.',
                       show_list(top_list(g_c, 'scorer', 'passer', 5, 'assists'), cls='prow two')
                       + '<p class="note" style="margin-top:.6rem">Feeders</p>'
                       + show_list(top_list(r_c, 'passer', 'scorer', 5, 'assists'), cls='prow two')))
    items = []
    for s in reversed(seasons):
        gs, rs = gave[gave['season'] == s], got[got['season'] == s]
        for c in sorted(set(gs['team']) | set(rs['team'])):
            g1, r1 = gs[gs['team'] == c], rs[rs['team'] == c]
            parts = [f'<b>{len(g1)}</b> assists to teammates', f'<b>{len(r1)}</b> baskets assisted']
            if len(g1):
                t = g1['scorer'].value_counts()
                t = t[t == t.max()].sort_index().index[0]
                parts.append(f'top target {plink(t)} ({int((g1["scorer"] == t).sum())})')
            if len(r1):
                f_ = r1['passer'].value_counts()
                f_ = f_[f_ == f_.max()].sort_index().index[0]
                parts.append(f'top feeder {plink(f_)} ({int((r1["passer"] == f_).sum())})')
            items.append(f'<li><div class="h"><span class="nw">{season_label(s)}</span>{team_link(c, s)}</div>'
                         f'<p class="m">{" · ".join(parts)}</p></li>')
    lede = []
    if ta:
        t0 = gave['scorer'].value_counts()
        t0 = t0[t0 == t0.max()].sort_index().index[0]
        lede.append(f'{esc(nm)} has {len(gave):,} assists in the data ({yrs}); his favorite target is {esc(name(t0))}, '
                    f'{int((gave["scorer"] == t0).sum())} times.')
    if tf:
        f0 = got['passer'].value_counts()
        f0 = f0[f0 == f0.max()].sort_index().index[0]
        lede.append(f'Nobody has set him up more than {esc(name(f0))} ({int((got["passer"] == f0).sum())}).')
    th = trade_him(pid)
    head = (f'<div class="namebk">{face(pid, 56)}<div class="hdr hm-th-row"><h1>{esc(nm)} passing</h1>{th}</div></div>')
    links = [(f'{nm} lineups', LB.player_url(pid)) if pid in LB.PSLUG else None]
    tu = teammates_url(pid)
    if tu:
        links.append((f'{nm} Teammates Score', tu))
    links.append(('Passing duos today', f'{SITE}/'))
    lk = ''.join(f'<a href="{u}">{esc(t)}</a>' for t, u in [x for x in links if x])
    body = [f'<p class="lede">{" ".join(lede)}</p>' if lede else '', LB.tabs(panels),
            block('Season by season', 'Each team and season, with the team\'s name that year.', '<ol class="ssn2">' + ''.join(items) + '</ol>', 'seasons'),
            block('More', None, f'<div class="lk">{lk}</div>'),
            share_block(hub_url(pid), f'{nm}\'s favorite passing targets and the teammates who feed him.', card('passing', FRONT))]
    return shell(f'/p/{pslug(pid)}/', f'{nm} assists: top targets and feeders | HoopsMatic',
                 f'Who {nm} assists most and who assists him most, {yrs}, season by season.',
                 f'{nm} passing', esc(f'Assists given and received, {yrs}, regular season.'), '\n'.join(x for x in body if x),
                 card('passing', FRONT), noindex=True, head_html=head, trade_js=bool(th)), bool(th)


def page_alltime(ctx):
    cur = ctx['cur']
    C = ctx['career'].head(100)
    items = []
    for i, r in enumerate(C.itertuples(), 1):
        sp = season_label(r.f) if r.f == r.l else f'{season_label(r.f)} to {season_label(r.l)}'
        items.append(pair_row(i, r.lo, r.hi, r.n_lh, r.n_hl, sp))
    S = ctx['A'].groupby(['season', 'team', 'passer', 'scorer']).size().rename('n').reset_index()
    S = S.sort_values(['n', 'season', 'passer'], ascending=[False, True, True]).head(50)
    single = []
    for i, r in enumerate(S.itertuples(), 1):
        lo_, hi_ = (r.passer, r.scorer) if int(r.passer) < int(r.scorer) else (r.scorer, r.passer)
        u = duo_url(lo_, hi_)
        go = f' · <a href="{u}">duo page</a>' if u else ''
        single.append(f'<div class="pr"><span class="rk">{i}</span><span class="fc">{face(r.passer, 36)}{face(r.scorer, 36)}</span>'
                      f'<span class="pt">{plink(r.passer)} to {plink(r.scorer)}'
                      f'<span class="sm">{season_label(r.season)} <a href="{LB.team_season_url(r.team, r.season) if r.season != cur else team_url(r.team)}">{esc(LB.team_name(r.team, r.season))}</a>{go}</span></span>'
                      f'<span class="big">{r.n}<small>assists</small></span></div>')
    cov = (f'Covers every regular season from 1996-97 to {season_label(cur)} ({season_label(cur)} still in progress, '
           f'games through {LB.ap_date(ctx["end"])}). Playoffs are not included.')
    top = C.iloc[0]
    a, b = (top.lo, top.hi) if top.n_lh >= top.n_hl else (top.hi, top.lo)
    lede = (f'No pair of teammates has set each other up more than {esc(name(a))} and {esc(name(b))}: '
            f'{int(top.n):,} assists between them, {int(max(top.n_lh, top.n_hl)):,} one way and {int(min(top.n_lh, top.n_hl)):,} the other.')
    body = [f'<p class="lede">{lede}</p>', f'<p class="note">{cov}</p>',
            block('Most assists between two teammates', 'Both directions added up, all seasons together.', show_list(items, show=20, cls='prow two'), 'pairs'),
            block('Most assists to one teammate in a season', 'One direction, one season, the team as it was called that year.',
                  show_list(single, show=20, cls='prow two'), 'single'),
            share_block(SITE + '/all-time/', 'The NBA teammates who have assisted each other the most since 1996-97.', card('passing-all-time', {'kind': 'alltime'}))]
    return shell('/all-time/', 'Best NBA Passing Duos Since 1996-97: Most Assists Between Teammates | HoopsMatic',
                 f'The NBA teammates with the most assists to each other since 1996-97, both directions, and the biggest single-season connections. Seasons covered: 1996-97 to {season_label(cur)}.',
                 'Best passing duos since 1996-97', esc(cov), '\n'.join(body), card('passing-all-time', {'kind': 'alltime'}), active='alltime')


def page_404():
    return shell('/404.html', 'Page not found | HoopsMatic', 'This passing page does not exist.', 'Page not found',
                 f'That page does not exist. Try <a href="{SITE}/">today\'s passing duos</a>.', '', card('passing', FRONT), noindex=True)


# ── output ────────────────────────────────────────────────────────────────

def write(rel, text, pages):
    p = os.path.join(OUT, rel.lstrip('/'))
    if p.endswith('/'):
        p = os.path.join(p, 'index.html')
    os.makedirs(os.path.dirname(p), exist_ok=True)
    old = None
    if os.path.exists(p):
        with open(p, encoding='utf-8') as f:
            old = f.read()
    if old != text:
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
    if pages is not None:
        for now, before in UNDATED.items():
            text = text.replace(now, before)
        pages[rel] = hashlib.sha256(text.encode('utf-8')).hexdigest()


def sitemap(pages, today):
    """lastmod moves only for a page whose bytes changed (data/passing/page_hashes.json)."""
    p = os.path.join(PDATA, 'page_hashes.json')
    old = {}
    if os.path.exists(p):
        with open(p) as f:
            old = json.load(f)
    new = {}
    for rel in sorted(pages):
        h = pages[rel]
        prev = old.get(rel)
        new[rel] = {'hash': h, 'lastmod': prev['lastmod'] if prev and prev['hash'] == h else today}
    with open(p, 'w') as f:
        json.dump(new, f, indent=0, sort_keys=True)
        f.write('\n')
    body = '\n'.join(f'<url><loc>{SITE}{rel}</loc><lastmod>{v["lastmod"]}</lastmod></url>' for rel, v in new.items())
    with open(os.path.join(OUT, 'sitemap.xml'), 'w') as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + body + '\n</urlset>\n')


def prune(keep):
    """Remove pages of ours that are no longer built (a duo that dropped under
    the threshold, a renamed slug). Only index.html files under duo/, p/ and
    team/ are ever removed."""
    for sub in ('duo', 'p', 'team'):
        base = os.path.join(OUT, sub)
        if not os.path.isdir(base):
            continue
        for d in os.listdir(base):
            f = os.path.join(base, d, 'index.html')
            if os.path.exists(f) and f'/{sub}/{d}/' not in keep:
                os.remove(f)
                os.rmdir(os.path.join(base, d))


def load_json(fn, default):
    p = os.path.join(PDATA, fn)
    if os.path.exists(p):
        with open(p) as f:
            return json.load(f)
    return default


ICONS = {}


def build(today=None):
    global NAMES, HUBS, DUO_PAGES, ROSTER, LINKS, CTX, SLUG_COUNT, ICONS, CARDS
    today = today or dt.datetime.now(dt.timezone.utc).date().isoformat()
    ICONS = load_icons()
    CARDS = {}
    LB.FONT_V = LB.font_v()
    LB.FACE_V = LB.faces_v()
    lineups, records, cur_games, cur, names = LB.load_seasons()
    pnames = load_json('names.json', {})
    NAMES = dict(pnames)
    NAMES.update(names)
    LB.NAMES = NAMES
    duos = LB.duos_of(lineups)
    _, _, slugs, _, _, _, _ = LB.build_players(lineups, duos)
    LB.PSLUG = slugs
    LB.CTX = {'cur': cur}
    CTX = {'cur': cur}
    ROSTER = load_json('roster.json', {})
    lk = load_json('links.json', {})
    LINKS = {'teammates': set(lk.get('teammates', [])), 'h2h': set(lk.get('h2h', []))}

    A = load_assists(cur)
    # never past Lineup Lab's own last game, so the two sections always agree
    if cur_games is not None and len(cur_games):
        A = A[(A['season'] < cur) | (A['date'] <= cur_games['game_date'].max())].reset_index(drop=True)
    SLUG_COUNT = {}
    for pid in set(A['passer']) | set(A['scorer']):
        s = LB.ascii_slug(name(pid))
        SLUG_COUNT[s] = SLUG_COUNT.get(s, 0) + 1
    A_cur = A[A['season'] == cur]
    end = A_cur['date'].max()
    start = max(A_cur['date'].min(), (dt.date.fromisoformat(end) - dt.timedelta(days=RECENT_DAYS - 1)).isoformat())
    pairs_ts = pair_table(A, ['season', 'team'])
    career = pair_table(A, [])
    span = A.groupby(['lo', 'hi'])['season'].agg(['min', 'max']).rename(columns={'min': 'f', 'max': 'l'})
    career = career.join(span, on=['lo', 'hi']).sort_values(['n', 'lo'], ascending=[False, True]).reset_index(drop=True)
    season_pairs = pairs_ts[pairs_ts['season'] == cur].groupby(['lo', 'hi'], as_index=False)['n'].sum()
    season_pairs = season_pairs.sort_values(['n', 'lo'], ascending=[False, True])

    # which duos get a page, and which way round its address reads
    want = set(map(tuple, career.loc[career['n'] >= DUO_PAGE_CAREER, ['lo', 'hi']].to_numpy()))
    want |= set(map(tuple, season_pairs.loc[season_pairs['n'] >= DUO_PAGE_SEASON, ['lo', 'hi']].to_numpy()))
    cidx = career.set_index(['lo', 'hi'])
    DUO_PAGES = {}
    for lo, hi in sorted(want):
        r = cidx.loc[(lo, hi)]
        DUO_PAGES[(lo, hi)] = (lo, hi) if r['n_lh'] >= r['n_hl'] else (hi, lo)
    indexed = []
    for lo, hi in season_pairs[['lo', 'hi']].itertuples(index=False):
        if len(indexed) >= TOP_DUOS_SEASON:
            break
        if (lo, hi) in DUO_PAGES:
            indexed.append((lo, hi))
    for lo, hi in career[['lo', 'hi']].itertuples(index=False):
        if len(indexed) >= INDEX_DUOS:
            break
        if (lo, hi) in DUO_PAGES and (lo, hi) not in indexed:
            indexed.append((lo, hi))
    indexed = set(indexed)

    # player hubs: everyone in a duo page, anyone with enough assists both ways, and everyone on a roster now
    inv = pd.concat([A['passer'], A['scorer']]).value_counts()
    HUBS = set(inv[inv >= HUB_MIN].index)
    for lo, hi in DUO_PAGES:
        HUBS |= {lo, hi}
    HUBS |= {p for p in ROSTER if p in inv.index}

    # record together, for every team-season of every duo page
    targets = {}
    ts = pairs_ts.merge(pd.DataFrame(list(DUO_PAGES.keys()), columns=['lo', 'hi']), on=['lo', 'hi'])
    for s, part in ts.groupby('season'):
        targets[int(s)] = set(zip(part['team'], part['lo'], part['hi']))
    rec = {}
    nm_tmp = {}
    for s, tg in targets.items():
        for (team, lo, hi), wl in games_together(s, tg, nm_tmp).items():
            rec[(s, team, lo, hi)] = wl
    duo_ix = {(int(r.season), r.team, r.p1, r.p2): r._asdict() for r in duos.itertuples()}

    # ball sharing: this season, last 30 days, every past season
    share_hist = {int(s): ball_sharing(part) for s, part in A.groupby('season')}
    CTX.update(cur=cur, end=end, start=start, A=A, A_cur=A_cur, recent=A_cur[A_cur['date'] >= start],
               pairs_ts=pairs_ts, career=career, share_cur=share_hist[cur], share_hist=share_hist,
               team_codes=set(A['team'].unique()),
               by_pair=A.groupby(['lo', 'hi']).indices, by_passer=A.groupby('passer').indices,
               by_scorer=A.groupby('scorer').indices, records=rec, duo_ix=duo_ix, indexed_duos=indexed)
    ctx = CTX

    pages = {}
    keep = set()
    write_assets()
    write('/', page_index(ctx), pages)
    write('/all-time/', page_alltime(ctx), pages)
    node_counts = {}
    for slug in sorted(LB.SLUG_TEAM):
        h, nn = page_team(ctx, slug)
        node_counts[slug] = nn
        write(f'/team/{slug}/', h, pages)
        keep.add(f'/team/{slug}/')
    n_duo = n_idx = 0
    for lo, hi in sorted(DUO_PAGES):
        h, idx = page_duo(ctx, lo, hi)
        path = duo_path(lo, hi)
        write(path, h, pages if idx else None)
        keep.add(path)
        rp, rh = reverse_stub(ctx, lo, hi)
        if rp != path:
            write(rp, rh, None)
            keep.add(rp)
        n_duo += 1
        n_idx += idx
    n_hub = n_btn = 0
    for pid in sorted(HUBS, key=int):
        h, btn = page_hub(ctx, pid)
        write(f'/p/{pslug(pid)}/', h, None)
        keep.add(f'/p/{pslug(pid)}/')
        n_hub += 1
        n_btn += btn
    write('/404.html', page_404(), None)
    prune(keep)
    import passing_cards
    passing_cards.render(CARDS, OUT, PDATA)
    sitemap(pages, today)
    print(f'passing: {len(pages)} indexable pages, {n_duo} duo pages ({n_idx} indexable), {n_hub} player hubs '
          f'({n_btn} with Trade him?), fewest network nodes {min(node_counts.values())}, games through {end}')
    return ctx, pages, node_counts


if __name__ == '__main__':
    build()
    sys.exit(0)
