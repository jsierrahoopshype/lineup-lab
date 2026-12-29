// Global Rating+ and Real Value for every player, as one small file for the
// Trade Machine's "What this trade does" section (hoopsmatic.com/):
// docs/data/ratings-<YYYY>.json, served at /lineups/data/ratings-<YYYY>.json.
//
// The numbers come finished from hoopsmatic.com (ADDRESS); nothing is worked
// out here. Columns are read by name. An answer that is older than
// MAX_AGE_HOURS, has fewer than MIN_PLAYERS players in either list, misses a
// column or has more than a few unreadable rows is refused: the previous file
// stays as it is.
//
// A refused or blocked read is not a failure by itself. Each good read stamps
// data/ratings_checked.json (also when no number changed); the run fails only
// when the last good read is ALERT_HOURS old. The owner's daily job check, in
// another repo, reports a job that keeps failing.
//
// The file keeps its "updated" time when the numbers have not changed.
//
// Run: node build/lineup_lab_ratings.mjs [season]   (season as the source: 2027 = 2026-27)
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

export const ADDRESS = 'https://hoopsmatic.com/api/rm-ratings';
export const MAX_AGE_HOURS = 6;     // the numbers are renewed every hour, this job runs every 3
export const MIN_PLAYERS = 300;     // the Trade Machine refuses a file with fewer
export const ALERT_HOURS = 24;
const HEADERS = { 'User-Agent': 'Mozilla/5.0 (compatible; lineup-lab-ratings/1.0)', Referer: 'https://hoopsmatic.com/' };
const WAITS = [5, 20, 60];          // seconds before each new try
const HOUR = 3600000;

// { player: number } from one list of the answer, or an error saying what is wrong with it.
function column(list, name, what, round) {
  if (!list || !Array.isArray(list.cols) || !Array.isArray(list.rows)) throw new Error(what + ': the list is missing');
  const p = list.cols.indexOf('player'), n = list.cols.indexOf(name);
  if (p < 0 || n < 0) throw new Error(what + ': no "' + (p < 0 ? 'player' : name) + '" column');
  const out = {};
  for (const r of list.rows) if (Array.isArray(r) && typeof r[p] === 'string' && r[p] && Number.isFinite(r[n])) out[r[p]] = round(r[n]);
  const have = Object.keys(out).length;
  if (have < MIN_PLAYERS) throw new Error(what + ': ' + have + ' players (minimum ' + MIN_PLAYERS + ')');
  if (have < list.rows.length * 0.95) throw new Error(what + ': only ' + have + ' of ' + list.rows.length + ' rows are readable');
  return out;
}

// The answer's text -> { gr, rv, good }. Throws when it can't be used.
export function readAnswer(text, now = new Date()) {
  let a;
  try { a = JSON.parse(text); } catch (e) { throw new Error('the answer is not JSON'); }
  const hours = (now - new Date((a && a.good) || NaN)) / HOUR;
  if (!(hours > -1 && hours <= MAX_AGE_HOURS)) throw new Error('the numbers are too old or have no date (' + String(a && a.good).slice(0, 30) + ')');
  return {
    gr: column(a.globalRating, 'rating', 'Global Rating+', (x) => Math.round(x * 100) / 100),
    rv: column(a.realValue, 'value', 'Real Value', Math.round),
    good: new Date(a.good).toISOString(),
  };
}

// Up to four tries. Returns { result } or { why }, plus what every try got.
export async function read(fetcher = fetch, wait = (s) => new Promise((r) => setTimeout(r, s * 1000)), now = () => new Date()) {
  const tries = [];
  for (let i = 0; i <= WAITS.length; i++) {
    if (i) await wait(WAITS[i - 1]);
    try {
      const r = await fetcher(ADDRESS, { headers: HEADERS, signal: AbortSignal.timeout(30000) });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const result = readAnswer(await r.text(), now());
      tries.push('ok');
      return { result, tries };
    } catch (e) { tries.push(String((e && e.message) || e).slice(0, 160)); }
  }
  return { why: tries[tries.length - 1], tries };
}

export function fileFor(result, season, previous) {
  const sorted = (o) => Object.fromEntries(Object.keys(o).sort().map((k) => [k, o[k]]));
  const body = { season: (Number(season) - 1) + '-' + String(season).slice(2), source: { gr: 'rm-ratings', rv: 'rm-ratings' }, gr: sorted(result.gr), rv: sorted(result.rv) };
  const numbers = (f) => JSON.stringify([f.season, f.gr, f.rv]);
  return { updated: previous && numbers(previous) === numbers(body) ? previous.updated : result.good, ...body };
}

// No good read for ALERT_HOURS, or no record of one: time to alert.
export function overdue(lastGood, now = new Date()) {
  return !((now - new Date(lastGood || NaN)) / HOUR < ALERT_HOURS);
}

// One run. Returns the exit code: 0 fine (also after a blocked read), 1 alert.
export async function run({ out, stamp, season, reader = read, now = () => new Date(), log = console.log }) {
  const load = (f) => { try { return JSON.parse(readFileSync(f, 'utf8')); } catch (e) { return null; } };
  const prev = load(out), last = (load(stamp) || {}).checked || (prev && prev.updated);
  const { result, why, tries } = await reader();
  if (!result) {
    const late = overdue(last, now());
    log((late ? '::error::' : '::warning::') + 'Ratings not refreshed: ' + why + '. The previous file stays. Last good read: ' + (last || 'none') + '. Tries: ' + tries.join(' | '));
    return late ? 1 : 0;
  }
  const file = fileFor(result, season, prev);
  mkdirSync(dirname(out), { recursive: true });
  writeFileSync(out, JSON.stringify(file) + '\n');
  writeFileSync(stamp, JSON.stringify({ checked: now().toISOString() }) + '\n');
  log('Global Rating+ ' + Object.keys(file.gr).length + ', Real Value ' + Object.keys(file.rv).length + ' players' + (prev && prev.updated === file.updated ? ' (unchanged)' : ' (updated)') + ', tries: ' + tries.join(' | '));
  return 0;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const root = join(dirname(fileURLToPath(import.meta.url)), '..');
  const season = process.argv[2] || readFileSync(join(root, 'data/current/season.txt'), 'utf8').trim();
  process.exitCode = await run({ season, out: join(root, 'docs/data/ratings-' + season + '.json'), stamp: join(root, 'data/ratings_checked.json') });
}
