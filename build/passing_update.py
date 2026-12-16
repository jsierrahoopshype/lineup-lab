"""Download step for the passing section (https://hoopsmatic.com/lineups/passing/).

Same source as the rest of Lineup Lab: Ramiro Bentes' public play-by-play
(https://github.com/ramirobentes/nba_data release files, loaded by the
MIT-licensed https://github.com/ramirobentes/nbadatar). No key, no token.

What it keeps in this repo (data/passing/):
  assists_<YYYY>.parquet
      Every assisted made field goal of one season: game, date, team, passer,
      scorer, zone (0 rim, 1 mid-range, 2 three), points, and the shot's spot
      on the floor where the source has one (x, y in tenths of a foot from
      the rim, the left corner negative). Finished seasons are extracted once
      and never re-fetched; the season in progress is rewritten every run.
  shots_<YYYY>.csv
      The season in progress has no x/y in the play-by-play, so the spot comes
      from HoopsMatic's own shot charts (https://hoopsmatic.com/shot-charts/),
      joined on game id + event number. A cache: only scorers with a new
      assisted make are read again. Any error keeps the old cache.
  links.json
      Which Teammates Score and Head-to-Head pages exist (their sitemaps on
      hoopsmatic.com), so a duo page links there only to a page that is live.
      Any error keeps the old file.

Safety: the season in progress is replaced only if the new file parses and has
at least as many games as our copy. Otherwise the run fails and nothing
changes.

Season numbers follow the source: 2027 means 2026-27.
"""
import io
import json
import os
import re
import sys
import urllib.error
import urllib.request

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASS = os.path.join(ROOT, 'data', 'passing')
CUR_FILE = os.path.join(ROOT, 'data', 'current', 'season.txt')
RELEASE = 'https://github.com/ramirobentes/nba_data/releases/download'
SHOTS = 'https://hoopsmatic.com/shot-charts/data/players'
FIRST_SEASON = 1997
UA = {'User-Agent': 'hoopsmatic-lineup-lab (+https://hoopsmatic.com/lineups/passing/)'}

RIM_FT = 4.0  # "at the rim": within four feet of the basket (the restricted area)
RIM_WORDS = re.compile(r'layup|dunk|tip|alley|putback|finger roll', re.I)
FT_RE = re.compile(r"(\d+)'")
PID_RE = re.compile(r'^(\d+) ')


def fetch(url, timeout=120):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def pbp_url(season):
    return f'{RELEASE}/pbp/pbp_regular_{season}.parquet'


def path_assists(season):
    return os.path.join(PASS, f'assists_{season}.parquet')


def _pid(col):
    return pd.to_numeric(col.fillna('').str.extract(PID_RE, expand=False), errors='coerce')


def assists_from_pbp(d, season):
    """Play-by-play -> one row per assisted made field goal.

    Zone and spot by era of the source:
      1996-97 to 2015-16: no x/y. Three from the points; the rim from the
        distance written in the description (4 feet or less) or, when there
        is none, a layup, dunk or tip.
      2016-17 to 2024-25: x/y in tenths of a foot (the NBA's shot-chart frame).
      2025-26: x/y as a share of the floor (0-100), converted to that frame.
      2026-27 on: a distance but no x/y (the spot is joined from shot charts).
    """
    m = d[(d['msg_type'] == 1) & d['player2_name'].notna()].copy()
    m['passer'] = _pid(m['player2_name'])
    m['scorer'] = _pid(m['player1_name'])
    m = m[m['passer'].notna() & m['scorer'].notna() & (m['passer'] != m['scorer'])]
    pts = m['shot_pts'].fillna(2).astype(int)
    x = pd.Series(np.nan, index=m.index)
    y = pd.Series(np.nan, index=m.index)
    dist = m['shot_distance'].astype(float) if 'shot_distance' in m else pd.Series(np.nan, index=m.index)
    lx, ly = m['locX'].astype(float), m['locY'].astype(float)
    if lx.notna().any():
        if lx.max() <= 100 and lx.min() >= 0 and season >= 2026:
            # share of the floor: x along its 94 feet, y across its 50; the
            # rim is 5.25 feet in from either baseline. Fold the far end onto
            # the near one and keep the left corner negative.
            near = lx < 50
            along = np.where(near, lx, 100 - lx) / 100 * 94 - 5.25
            side = np.where(near, ly - 50, 50 - ly) / 100 * 50
            x = pd.Series(np.round(-side * 10), index=m.index)
            y = pd.Series(np.round(along * 10), index=m.index)
        else:
            x, y = lx.round(), ly.round()
        xy_dist = np.hypot(x, y) / 10
        dist = dist.where(dist.notna(), xy_dist)
    desc_ft = pd.to_numeric(m['description'].fillna('').str.extract(FT_RE, expand=False), errors='coerce')
    dist = dist.where(dist.notna(), desc_ft)
    words = m['description'].fillna('').str.contains(RIM_WORDS)
    rim = np.where(dist.notna(), dist <= RIM_FT, words)
    zone = np.where(pts == 3, 2, np.where(rim, 0, 1))
    gid = m['game_id'].astype(str)
    out = pd.DataFrame({
        'game_id': gid.values,
        'ev': m['event_num'].astype(int).values,
        'date': m['game_date'].astype(str).str.slice(0, 10).values,
        'team': m['team_abb'].astype(str).values,
        'passer': m['passer'].astype(np.int32).values,
        'scorer': m['scorer'].astype(np.int32).values,
        'zone': zone.astype(np.int8),
        'pts': pts.astype(np.int8).values,
        'x': x.astype('Int16').values,
        'y': y.astype('Int16').values,
    })
    return out.sort_values(['date', 'game_id', 'ev']).reset_index(drop=True)


def names_from_pbp(d):
    """NBA id -> name, from the 'id Name' strings of the play-by-play."""
    out = {}
    for col in ('player1_name', 'player2_name'):
        for s in d[col].dropna().unique():
            pid, _, nm = s.partition(' ')
            if pid.isdigit() and nm:
                out[pid] = nm
    return out


def read_pbp(season):
    b = fetch(pbp_url(season))
    if b is None:
        raise SystemExit(f'Season {season}: play-by-play file missing at the source')
    return pd.read_parquet(io.BytesIO(b))


def save_names(new):
    p = os.path.join(PASS, 'names.json')
    old = {}
    if os.path.exists(p):
        with open(p) as f:
            old = json.load(f)
    old.update(new)
    with open(p, 'w') as f:
        json.dump(old, f, indent=0, sort_keys=True, ensure_ascii=False)
        f.write('\n')


def ensure_finished(season):
    p = path_assists(season)
    if os.path.exists(p):
        return
    d = read_pbp(season)
    a = assists_from_pbp(d, season)
    if len(a) < 20000:
        raise SystemExit(f'Season {season}: only {len(a)} assisted makes, refusing to save')
    a.to_parquet(p, index=False, compression='zstd')
    save_names(names_from_pbp(d))
    print(f'passing: saved {season} ({len(a)} assisted makes)')


def refresh_current(season):
    d = read_pbp(season)
    a = assists_from_pbp(d, season)
    p = path_assists(season)
    if os.path.exists(p):
        old = pd.read_parquet(p, columns=['game_id'])
        if a['game_id'].nunique() < old['game_id'].nunique():
            raise SystemExit(f'Season {season}: the source now has fewer games with assists '
                             f'({a["game_id"].nunique()}) than our copy ({old["game_id"].nunique()}); keeping our copy')
    a.to_parquet(p, index=False, compression='zstd')
    save_names(names_from_pbp(d))
    print(f'passing: {season} has {len(a)} assisted makes in {a["game_id"].nunique()} games through {a["date"].max()}')
    return a


# ── shot spots for the season in progress (HoopsMatic shot charts) ────────

def shots_path(season):
    return os.path.join(PASS, f'shots_{season}.csv')


def spots_for(pid, season_start):
    """{(game id, event number): (x, y)} for one player's shots in the
    season that starts in season_start, from his shot-charts file."""
    b = fetch(f'{SHOTS}/{int(pid) // 100}/{int(pid)}.json', timeout=60)
    if b is None:
        return {}
    d = json.loads(b)
    c = d['shots']
    gc = d['game_codes']
    if 'e' not in c:
        return {}
    out = {}
    for i, s in enumerate(c['s']):
        if s != season_start or c['m'][i] != 1:
            continue
        g = str(gc[c['g'][i]]).zfill(10)
        out[(g, int(c['e'][i]))] = (int(c['x'][i]), int(c['y'][i]))
    return out


def refresh_spots(season, a):
    """Fill shots_<season>.csv for every assisted make not cached yet. Reads
    one shot-charts file per scorer with a missing spot; a scorer whose file
    does not have the shot yet is tried again next run. Never fails the run."""
    p = shots_path(season)
    have = pd.DataFrame(columns=['game_id', 'ev', 'x', 'y'])
    if os.path.exists(p):
        have = pd.read_csv(p, dtype={'game_id': str})
    done = set(zip(have['game_id'], have['ev'].astype(int)))
    need = a[[(g, int(e)) not in done for g, e in zip(a['game_id'], a['ev'])]]
    if need.empty:
        print('passing spots: nothing new')
        return
    rows = []
    misses = 0
    for pid, part in need.groupby('scorer'):
        try:
            sp = spots_for(pid, season - 1)
        except Exception as e:  # noqa: BLE001 - one bad file never stops the run
            print(f'passing spots: {pid} skipped ({e})')
            misses += 1
            continue
        for g, ev in zip(part['game_id'], part['ev']):
            xy = sp.get((g, int(ev)))
            if xy:
                rows.append({'game_id': g, 'ev': int(ev), 'x': xy[0], 'y': xy[1]})
    if rows:
        have = pd.concat([have, pd.DataFrame(rows)], ignore_index=True)
        have = have.drop_duplicates(['game_id', 'ev']).sort_values(['game_id', 'ev'])
        have.to_csv(p, index=False)
    print(f'passing spots: {len(rows)} new of {len(need)} needed, {misses} files skipped')


# ── which Teammates Score and Head-to-Head pages exist ────────────────────

SITEMAPS = {'teammates': 'https://hoopsmatic.com/teammates/sitemap.xml',
            'h2h': 'https://hoopsmatic.com/head-to-head/sitemap.xml'}
TM_RE = re.compile(r'<loc>https://hoopsmatic\.com/teammates/p/([a-z0-9-]+)\.html</loc>')
H2H_RE = re.compile(r'<loc>https://hoopsmatic\.com/head-to-head/([a-z0-9-]+-vs-[a-z0-9-]+)/</loc>')


def refresh_links():
    p = os.path.join(PASS, 'links.json')
    out = {}
    try:
        tm = fetch(SITEMAPS['teammates'], timeout=60).decode('utf-8')
        h2 = fetch(SITEMAPS['h2h'], timeout=60).decode('utf-8')
        out['teammates'] = sorted(set(TM_RE.findall(tm)))
        out['h2h'] = sorted(set(H2H_RE.findall(h2)))
    except Exception as e:  # noqa: BLE001 - keep the previous lists
        print(f'passing links: kept previous lists ({e})')
        return
    if len(out['teammates']) < 200 or len(out['h2h']) < 200:
        print('passing links: lists look short, kept previous')
        return
    with open(p, 'w') as f:
        json.dump(out, f, indent=0)
        f.write('\n')
    print(f'passing links: {len(out["teammates"])} Teammates Score pages, {len(out["h2h"])} Head-to-Head pages')


# ── current rosters, for the "Trade him?" button ──────────────────────────

ROSTER_URL = 'https://hoopsmatic.com/hoopsmatic-trade-him.json'
SLUG_RE = re.compile(r'^[a-z0-9]+(-[a-z0-9]+)*$')


def refresh_roster():
    """data/passing/roster.json: NBA id -> [Trade Machine team slug, second
    team slug] for every player on a current NBA roster, from the same public
    file the hoopsmatic.com Worker uses for its "Trade him?" button. Only clean
    entries are kept. Any error keeps the old file."""
    p = os.path.join(PASS, 'roster.json')
    try:
        d = json.loads(fetch(ROSTER_URL, timeout=60))
        out = {}
        for e in d['players'].values():
            pid, team, second = str(e[0]), str(e[1]), str(e[2])
            if pid.isdigit() and SLUG_RE.match(team) and SLUG_RE.match(second) and team != second:
                out[pid] = [team, second]
    except Exception as e:  # noqa: BLE001 - keep the previous file
        print(f'passing roster: kept previous file ({e})')
        return
    if len(out) < 300:
        print(f'passing roster: only {len(out)} players, kept previous file')
        return
    with open(p, 'w') as f:
        json.dump(out, f, indent=0, sort_keys=True)
        f.write('\n')
    print(f'passing roster: {len(out)} current-roster players')


def main():
    os.makedirs(PASS, exist_ok=True)
    with open(CUR_FILE) as f:
        cur = int(f.read().strip())
    for s in range(FIRST_SEASON, cur):
        ensure_finished(s)
    a = refresh_current(cur)
    refresh_spots(cur, a)
    refresh_links()
    refresh_roster()


if __name__ == '__main__':
    sys.exit(main())
