"""Passing section tests. Run from the repo root: python -m unittest discover -s tests -v

Unit tests need nothing but the code. Site tests check the built docs/passing/
and are skipped when it has not been built yet."""
import glob
import json
import os
import re
import sys
import unittest

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'build'))
import passing_update as U  # noqa: E402
import passing_build as P  # noqa: E402

DOCS = os.path.join(ROOT, 'docs', 'passing')
SITE = 'https://hoopsmatic.com/lineups/passing'


def pbp(rows):
    cols = ['game_id', 'event_num', 'game_date', 'msg_type', 'team_abb', 'player1_name', 'player2_name',
            'shot_pts', 'description', 'locX', 'locY', 'shot_distance']
    return pd.DataFrame([dict(zip(cols, r)) for r in rows], columns=cols)


class Units(unittest.TestCase):
    def test_only_assisted_makes_and_zones(self):
        d = pbp([
            ('1', 1, '2020-01-01', 1, 'BOS', '10 A B', '20 C D', 3, "A 25' 3PT Jump Shot", np.nan, np.nan, np.nan),
            ('1', 2, '2020-01-01', 1, 'BOS', '10 A B', '20 C D', 2, 'A Layup', np.nan, np.nan, np.nan),
            ('1', 3, '2020-01-01', 1, 'BOS', '10 A B', '20 C D', 2, "A 15' Jump Shot", np.nan, np.nan, np.nan),
            ('1', 4, '2020-01-01', 1, 'BOS', '10 A B', None, 2, 'A Dunk', np.nan, np.nan, np.nan),   # unassisted
            ('1', 5, '2020-01-01', 2, 'BOS', '10 A B', None, 2, 'MISS A', np.nan, np.nan, np.nan),   # miss
        ])
        a = U.assists_from_pbp(d, 2005)
        self.assertEqual(len(a), 3)
        self.assertEqual(list(a['zone']), [2, 0, 1])
        self.assertTrue((a['passer'] == 20).all() and (a['scorer'] == 10).all())

    def test_xy_from_tenths_of_a_foot(self):
        d = pbp([('1', 1, '2020-01-01', 1, 'BOS', '10 A B', '20 C D', 2, 'A Shot', 30.0, 10.0, np.nan),
                 ('1', 2, '2020-01-01', 1, 'BOS', '10 A B', '20 C D', 2, 'A Shot', 60.0, 80.0, np.nan)])
        a = U.assists_from_pbp(d, 2020)
        self.assertEqual(list(a['zone']), [0, 1])  # 3.2 ft is the rim, 10 ft is not
        self.assertEqual(int(a['x'][0]), 30)

    def test_share_of_floor_is_converted(self):
        # 2025-26: x along the floor, y across it (0-100). Rim 5.25 ft from the baseline.
        d = pbp([('1', 1, '2026-01-01', 1, 'BOS', '10 A B', '20 C D', 2, 'A Layup', 5.585, 50.0, 0.0),
                 ('1', 2, '2026-01-01', 1, 'BOS', '10 A B', '20 C D', 3, 'A 3PT', 94.415, 95.0, 22.5)])
        a = U.assists_from_pbp(d, 2026)
        self.assertEqual((int(a['x'][0]), int(a['y'][0])), (0, 0))
        # far end folded onto the near one: the right corner stays positive
        self.assertEqual((int(a['x'][1]), int(a['y'][1])), (225, 0))
        self.assertEqual(list(a['zone']), [0, 2])

    def test_ball_sharing_even_split(self):
        A = pd.DataFrame({'team': ['BOS'] * 4 + ['NYK'] * 4,
                          'passer': ['1', '2', '1', '2', '3', '3', '3', '4']})
        g = P.ball_sharing(A)
        self.assertAlmostEqual(g.loc['BOS', 'score'], 2.0)
        self.assertAlmostEqual(g.loc['NYK', 'score'], 1 / (0.75 ** 2 + 0.25 ** 2))
        self.assertEqual(g.index[0], 'BOS')

    def test_pair_table_both_ways(self):
        A = pd.DataFrame({'lo': ['1', '1', '1'], 'hi': ['2', '2', '2'], 'fwd': [1, 1, 0]})
        g = P.pair_table(A, [])
        self.assertEqual((int(g['n'][0]), int(g['n_lh'][0]), int(g['n_hl'][0])), (3, 2, 1))

    def test_shot_shares_add_up_to_100(self):
        self.assertEqual(P.whole_pcts([1, 1, 1]), [34, 33, 33])
        self.assertEqual(P.whole_pcts([702, 822, 9]), [46, 53, 1])  # a rare zone never reads 0%
        self.assertEqual(P.whole_pcts([0, 0, 5]), [0, 0, 100])
        self.assertEqual(P.whole_pcts([0, 0, 0]), [0, 0, 0])
        for z in ([713, 40, 1], [3, 5, 7], [999, 1, 1], [17, 0, 6]):
            self.assertEqual(sum(P.whole_pcts(z)), 100, z)

    def test_short_names_tell_brothers_apart(self):
        old = P.NAMES
        P.NAMES = {'1': 'Marcus Morris', '2': 'Markieff Morris', '3': 'Tim Duncan'}
        try:
            self.assertEqual(P.short_names('1', '2'), ('Marcus', 'Markieff'))
            self.assertEqual(P.short_names('1', '3'), ('Morris', 'Duncan'))
        finally:
            P.NAMES = old


@unittest.skipUnless(os.path.exists(os.path.join(DOCS, 'sitemap.xml')), 'docs/passing not built')
class Site(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = sorted(glob.glob(os.path.join(DOCS, '**', 'index.html'), recursive=True))
        with open(os.path.join(DOCS, 'sitemap.xml')) as f:
            cls.sitemap = f.read()
        cls.locs = re.findall(r'<url><loc>([^<]+)</loc><lastmod>(\d{4}-\d\d-\d\d)</lastmod></url>', cls.sitemap)

    def read(self, p):
        with open(p, encoding='utf-8') as f:
            return f.read()

    def url_of(self, p):
        rel = '/' + os.path.relpath(os.path.dirname(p), DOCS).replace(os.sep, '/') + '/'
        return SITE + ('/' if rel == '/./' else rel)

    def test_canonical_footer_and_sitemap(self):
        indexable = set()
        for p in self.pages:
            s = self.read(p)
            want = self.url_of(p)
            self.assertIn(f'<link rel="canonical" href="{want}">', s, p)
            self.assertIn(f'<meta property="og:url" content="{want}">', s, p)
            self.assertIn('href="mailto:ads@hoopsmatic.com"', s, p)
            self.assertIn('Anything wrong? Email us at', s, p)
            self.assertNotIn('github.io/lineup-lab', s, p)
            self.assertEqual(s.count('<h1>'), 1, p)
            self.assertNotIn('—', s, p)  # no em dashes
            if 'content="noindex' not in s:
                indexable.add(want)
        self.assertEqual(indexable, {u for u, _ in self.locs})

    def test_exactly_the_planned_pages_are_indexable(self):
        urls = [u for u, _ in self.locs]
        duos = [u for u in urls if '/duo/' in u]
        teams = [u for u in urls if '/team/' in u]
        self.assertEqual(len(duos), P.INDEX_DUOS)
        self.assertEqual(len(teams), 30)
        self.assertIn(SITE + '/', urls)
        self.assertIn(SITE + '/all-time/', urls)
        self.assertEqual(len(urls), 2 + 30 + P.INDEX_DUOS)
        self.assertFalse([u for u in urls if '/p/' in u])

    def test_team_networks_have_eight_players(self):
        for p in glob.glob(os.path.join(DOCS, 'team', '*', 'index.html')):
            self.assertGreaterEqual(self.read(p).count('class="nd"'), P.NET_MIN_NODES, p)

    def test_seasons_covered_note(self):
        s = self.read(os.path.join(DOCS, 'all-time', 'index.html'))
        self.assertIn('Covers every regular season from 1996-97 to', s)

    def test_trade_him_on_every_roster_hub(self):
        with open(os.path.join(ROOT, 'data', 'passing', 'roster.json')) as f:
            roster = json.load(f)
        n = 0
        for d in os.listdir(os.path.join(DOCS, 'p')):
            pid = d.rsplit('-', 1)[-1]
            s = self.read(os.path.join(DOCS, 'p', d, 'index.html'))
            if pid in roster:
                n += 1
                self.assertIn(f'trade-machine/?p={pid}&amp;t={roster[pid][0]},{roster[pid][1]}', s, d)
            else:
                self.assertNotIn('Trade him?', s, d)
        self.assertGreater(n, 300)

    def test_no_third_party_scripts(self):
        for p in self.pages[:400] + [os.path.join(DOCS, 'index.html')]:
            for src in re.findall(r'<script[^>]*src="([^"]+)"', self.read(p)):
                self.assertTrue(src.startswith('https://hoopsmatic.com/'), (p, src))

    def test_phone_share_button_starts_hidden(self):
        # .share-native has its own display, which would win over the hidden attribute
        self.assertIn('.share [hidden]{display:none}', self.read(os.path.join(DOCS, 'assets', 'passing.css')))
        self.assertIn("if(nb&&navigator.share){nb.hidden=false;", self.read(os.path.join(DOCS, 'assets', 'passing.js')))
        for p in self.pages:
            for b in re.findall(r'<button[^>]*class="share-native"[^>]*>', self.read(p)):
                self.assertIn(' hidden', b, p)

    def duo_pages(self):
        """Every real duo page (not the reverse-direction forwards)."""
        for p in glob.glob(os.path.join(DOCS, 'duo', '*', 'index.html')):
            s = self.read(p)
            if 'http-equiv="refresh"' not in s:
                yield p, s

    def test_three_pointers_last(self):
        for p, s in self.duo_pages():
            head = s[s.index('<table class="dt mx">'):].split('</thead>')[0]
            self.assertLess(head.index('Rim<'), head.index('Mid-range<'), p)
            self.assertLess(head.index('Mid-range<'), head.index('3PT<'), p)

    def test_duo_shot_mix_adds_up(self):
        for p, s in self.duo_pages():
            mix = s[s.index('<table class="dt mx">'):].split('</table>')[0]
            rows = re.findall(r'<tr><th scope="row">.*?</tr>', mix)
            self.assertEqual(len(rows), 2, p)
            for r in rows:
                v = [int(x) for x in re.findall(r'<td>(\d+)%</td>', r)]
                self.assertTrue(sum(v) == 100 or '<td>-</td>' in r, (p, v))

    def test_duo_headshots_have_names(self):
        for p, s in self.duo_pages():
            for alt in re.findall(r'<img[^>]*alt="([^"]*)"', s.split('</h1>')[0]):
                self.assertTrue(alt and alt in s.split('<h1>')[1], p)

    def test_duo_team_shown_once_per_stint(self):
        for p, s in self.duo_pages():
            if '<table class="dt sn">' not in s:
                self.assertIn('class="tm solo"', s, p)  # one season with one team
                continue
            tbl = s[s.index('<table class="dt sn">'):].split('</table>')[0]
            teams = re.findall(r'<tr class="st">.*?<span>([^<]+)</span>', tbl)
            self.assertTrue(teams, p)
            self.assertFalse([t for t, u in zip(teams, teams[1:]) if t == u], p)


if __name__ == '__main__':
    unittest.main()
