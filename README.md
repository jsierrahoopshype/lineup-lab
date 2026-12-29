# lineup-lab

NBA Lineups, served at https://hoopsmatic.com/lineups/ (the hoopsmatic-worker proxies this repo's GitHub Pages site, `docs/` on `main`).

Every NBA five-man lineup and duo since 1996-97, ranked by net rating, with the hottest lineups of the last seven days on the front page.

## Pages

- `/lineups/`: hottest lineups this week (refreshed daily in season), all 30 teams, every season, how the numbers work
- `/lineups/all-time/`: best and worst single-season lineups (min 1,000 possessions), most minutes together
- `/lineups/duos/`: best duos of the current season, best single-season duos ever (min 2,500), most minutes together
- `/lineups/season/<1999-00>/`: one season's league leaders
- `/lineups/<team>/`: one franchise, its best lineup every season (team slugs as in Salary Season Finder and Real Standings)
- `/lineups/<team>/<1999-00>/`: one team-season: best, worst and most-used lineups, best duos, record
  - Two-man pairs: the team's 12 most-used players; each cell is the net rating with both on the floor ("-" under 50 minutes together), the diagonal empty, a final "On court" column with each player's own on-court net (on phones, one "On court" line above his partner list), and a "Together vs. apart" view (net together minus the minutes-weighted net of each one without the other). A grid from 768px, a player picker and partner list on phones. Its CSS and JS live inside the block, so no other page changes.

### Passing (`/lineups/passing/`)

Who assists whom, from every assisted made basket in the same source's play-by-play (1996-97 to now, no gaps). Built by `build/passing_build.py` into `docs/passing/`, with its own sitemap at `/lineups/passing/sitemap.xml`.

- `/lineups/passing/`: daily dashboard. Hottest duos of the last 30 days and the season (both directions and combined), the latest game night's top connections, team ball-sharing 1 to 30.
- `/lineups/passing/team/<team>/`: this season's passing network (tap a player to highlight his connections in the page), a sortable table of every pair, the franchise season by season.
- `/lineups/passing/duo/<passer>-to-<scorer>/`: one pair (150+ assists between them all-time, or 20+ this season), one summary, one season table (the team named once per stint; a one-season pair has only the summary), shot mix (rim, mid-range, 3PT, each direction adding up to 100%), shot spots (2016-17 on), record and net rating together (Lineup Lab's own duo numbers), a one-row share bar. The reverse address is a noindex redirect.
- `/lineups/passing/p/<name>-<id>/`: one player's top targets and feeders (noindex), with "Trade him?" for current-roster players.
- `/lineups/passing/all-time/`: most assists between teammates, and the biggest single-season connections.
- Indexable: front page, 30 team pages, all-time list and 300 duo pages (this season's top 50 plus the all-time leaders). Everything else is noindex and out of the sitemap.
- Ball sharing: 1 / sum of each player's squared share of the team's assists, the number of players who would hand out the same assists if they split them evenly.

Passing data (`data/passing/`, written by `build/passing_update.py`):
- `assists_<YYYY>.parquet`: every assisted make (game, date, team, passer, scorer, zone, points, x/y). Finished seasons are saved once.
- `shots_<YYYY>.csv`: shot spots for the season in progress, from HoopsMatic shot charts (joined on game id + event number).
- `links.json`, `roster.json`: which Teammates Score / Head-to-Head pages exist, and current rosters for "Trade him?" (all read from hoopsmatic.com; any error keeps the old file).
- `page_hashes.json`, `cards.json`: sitemap dates and share-card versions.
- Share cards (`docs/passing/og/`) are drawn at build time with Poppins (`build/fonts/`, SIL Open Font License, never served).

## Data

Ramiro Bentes' public NBA data ([nba_data](https://github.com/ramirobentes/nba_data) release files, loaded by the MIT-licensed [nbadatar](https://github.com/ramirobentes/nbadatar)), built from NBA play-by-play. Regular season only. Credited on every page.

- `data/raw/lineup_stats_regular_<YYYY>.parquet`: every finished season, our own copy, downloaded once.
- `data/current/lineup_games_<YYYY>.csv`: the season in progress, one row per game, team and lineup, with the game date (from the same source's play-by-play file).
- `data/headshots.json`: NBA id to file in nba-headshots' `players/headshots/face/` (transparent cutouts).
- `docs/faces/<id>.webp`: portraits, copied from nba-headshots' `players/headshots/face-fill/` (the one headshot look of every HoopsMatic section: the face fills the circle) by `build/lineup_lab_faces.py`; `data/faces_state.json` records which version of each was copied. Players with no NBA photo show just their name (no initials circle).
- `data/heights.json`: NBA id to height in centimetres, from [Wikidata](https://www.wikidata.org) (public domain), refreshed nightly; every row of faces goes shortest to tallest, roughly point guard to center. Players with no height yet (mostly rookies) sit in the middle.
- `data/teams.json`: the 30 franchises (slugs, NBA ids for logos).
- `data/page_hashes.json`: each page's content hash and `<lastmod>`; a date moves only when that page's bytes change.
- `docs/data/ratings-<YYYY>.json`: Global Rating+ and Real Value for every player (names as on those pages), read every 3 hours by `build/lineup_lab_ratings.mjs` (`.github/workflows/lineup-lab-ratings.yml`) as finished numbers from hoopsmatic.com; the Trade Machine reads it at `/lineups/data/ratings-2027.json`. About 22 KB. `updated` moves only when a number changes. `data/ratings_checked.json` holds the time of the last good read; the job fails when that is 24 hours old, not when one read is blocked, and the owner's daily job check (in another repo) reports a job that keeps failing.
- `docs/data/minutes-<YYYY>.json`: this season's minutes per game, per team and NBA id (plus each player's total across teams and each team's games), built from `data/current`. The Trade Machine (`hoopsmatic.com/`) reads it at `/lineups/data/minutes-2027.json` for its depth charts. Not a page, not in the sitemap; it changes only when a new game is in.

- `docs/data/public/`: the public unit index other HoopsMatic sections read (every five shown with its numbers and where it is shown, player page URLs, leaderboard URLs), at `https://hoopsmatic.com/lineups/data/public/`. Format in [public-data.md](public-data.md).
- `data/rotations/`: which NBA Rotations player and unit pages exist, read from Rotations' public data on hoopsmatic.com by `build/lineup_lab_rotations.py`. Lineups links a player or a five to Rotations only when it is listed there.

Season numbers follow the source: `2027` is 2026-27.

## How it updates

`.github/workflows/lineup-lab-nightly.yml` runs at 21:35 and 12:35 UTC, on "Run workflow" and on pushes that change the build:

1. Unit tests.
2. `build/lineup_lab_update.py`: saves any finished season not yet in `data/raw`, downloads the current season, refuses a file with fewer games than our copy or with a game it would leave off the site (in the play-by-play without lineup rows for both teams) (the run fails, nothing changes), refreshes the headshot map.
3. `build/lineup_lab_heights.py`: refreshes the heights (keeps the old file if Wikidata is unreachable).
4. `build/lineup_lab_faces.py`: copies new or changed portraits from nba-headshots' face-fill folder.
5. `build/lineup_lab_rotations.py`: refreshes which NBA Rotations pages exist (this season every run, finished seasons weekly; keeps the old lists on any error, never fails the run).
6. `build/lineup_lab_build.py`: aggregates and writes `docs/`, `docs/data/public/` and `docs/sitemap.xml`.
   Then `build/passing_update.py` (allowed to fail without blocking the run) and `build/passing_build.py` write the passing section.
   Then `build/passing_update.py` (allowed to fail without blocking the run) and `build/passing_build.py` write the passing section.
7. Site tests (canonicals on hoopsmatic.com, footer, sitemap, public data).
8. Commits `data/` and `docs/` if anything changed.
9. `build/lineup_lab_verify_live.py`: every run, changes or not, waits up to 15 minutes for GitHub Pages and hoopsmatic.com (cache-busted) to both show "Games through" the newest game just built; the run fails otherwise.

No keys, tokens or secrets: the source is public and the workflow uses only the automatic `GITHUB_TOKEN`.

## Tests

```
python -m unittest discover -s tests -v
```
