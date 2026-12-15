"""Last step of the nightly: the live site must show the night just built.

Reads the newest game date in data/current (what this run built), then fetches
the front page from GitHub Pages and from hoopsmatic.com, cache-busted with
?v=<timestamp>, until both say "Games through <that date>." Exits non-zero
(red run, failure email) if either still shows anything else after the wait,
so a Pages build that failed or never started, or a proxy serving stale pages,
can no longer pass quietly. Runs on "No changes" nights too, so an earlier
deploy that never landed is caught on the next run.

Reads only public pages; no keys.
"""
import os
import sys
import time
import urllib.request

import pandas as pd

from lineup_lab_build import ap_date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CUR = os.path.join(ROOT, 'data', 'current')
URLS = ['https://jsierrahoopshype.github.io/lineup-lab/', 'https://hoopsmatic.com/lineups/']
UA = {'User-Agent': 'hoopsmatic-lineup-lab (+https://hoopsmatic.com/lineups/)'}
WAIT = int(os.environ.get('LIVE_WAIT_SECONDS', '900'))  # Pages usually lands in 1-3 minutes
EVERY = 30


def expected_stamp():
    with open(os.path.join(CUR, 'season.txt')) as f:
        season = f.read().strip()
    df = pd.read_csv(os.path.join(CUR, f'lineup_games_{season}.csv'), usecols=['game_date'], dtype=str)
    return f'Games through {ap_date(df["game_date"].max())}.'


def fetch(url):
    req = urllib.request.Request(f'{url}?v={int(time.time())}', headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode('utf-8', 'replace')


def main():
    want = expected_stamp()
    print(f'want: {want}')
    left = set(URLS)
    deadline = time.time() + WAIT
    while True:
        for url in sorted(left):
            try:
                ok = want in fetch(url)
                why = 'stale page'
            except Exception as e:  # noqa: BLE001 - retried until the deadline
                ok, why = False, str(e)
            if ok:
                print(f'live: {url}')
                left.discard(url)
            else:
                print(f'not yet: {url} ({why})')
        if not left:
            return 0
        if time.time() >= deadline:
            print(f'::error::Live site does not show "{want}" after {WAIT}s: {", ".join(sorted(left))}')
            return 1
        time.sleep(EVERY)


if __name__ == '__main__':
    sys.exit(main())
