// build/lineup_lab_ratings.mjs: what it accepts, what it refuses, when it alerts.
// Made-up players and numbers. Run: node --test tests/ratings.test.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { ADDRESS, readAnswer, read, fileFor, overdue, run } from '../build/lineup_lab_ratings.mjs';

const NOW = new Date('2026-12-29T15:00:00Z');
const ago = (h) => new Date(NOW - h * 3600000).toISOString();
const answer = (n = 320, change = () => {}) => {
  const a = {
    good: ago(1),
    realValue: { cols: ['rank', 'player', 'team', 'value'], rows: Array.from({ length: n }, (_, i) => [i + 1, 'Player ' + i, 'AAA', 1e6 + i + 0.4]), defenseMatched: n },
    globalRating: { cols: ['rank', 'player', 'team', 'rating', 'gp'], rows: Array.from({ length: n }, (_, i) => [i + 1, 'Player ' + i, 'AAA', i / 8, 20]) },
  };
  change(a);
  return JSON.stringify(a);
};
const replies = (...list) => { const seen = []; const f = async (url, o) => { seen.push([url, o.headers]); const r = list[Math.min(seen.length, list.length) - 1]; if (r instanceof Error) throw r; return { ok: r.status === 200, status: r.status, text: async () => r.body }; }; f.seen = seen; return f; };
const OK = { status: 200, body: answer() }, BLOCKED = { status: 403, body: '<html>robot check</html>' };
const waits = () => { const w = async (s) => { w.list.push(s); }; w.list = []; return w; };

test('a good answer: rating to two decimals, value in whole dollars', () => {
  const r = readAnswer(answer(), NOW);
  assert.equal(Object.keys(r.gr).length, 320);
  assert.equal(r.gr['Player 1'], 0.13);
  assert.equal(r.rv['Player 7'], 1000007);
});

test('columns are read by name: moving them changes nothing', () => {
  const moved = answer(320, (a) => { for (const t of [a.realValue, a.globalRating]) { t.cols.reverse(); t.rows.forEach((r) => r.reverse()); } });
  assert.deepEqual(readAnswer(moved, NOW), readAnswer(answer(), NOW));
});

test('refused: an old answer, no date, a date in the future', () => {
  assert.ok(readAnswer(answer(320, (a) => { a.good = ago(5.9); }), NOW));
  for (const good of [ago(6.1), ago(-3), undefined, 'soon']) assert.throws(() => readAnswer(answer(320, (a) => { a.good = good; }), NOW), /too old or have no date/);
});

test('refused: too few players in either list, or many unreadable rows', () => {
  assert.throws(() => readAnswer(answer(299), NOW), /299 players/);
  assert.throws(() => readAnswer(answer(320, (a) => { a.realValue.rows.length = 200; }), NOW), /Real Value: 200 players/);
  assert.throws(() => readAnswer(answer(320, (a) => { a.globalRating.rows.length = 0; }), NOW), /Global Rating\+: 0 players/);
  assert.throws(() => readAnswer(answer(400, (a) => { a.realValue.rows.slice(0, 40).forEach((r) => { r[3] = null; }); }), NOW), /only 360 of 400/);
});

test('refused: a missing column or list, and an answer that is not JSON', () => {
  for (const [k, c] of [['realValue', 'value'], ['realValue', 'player'], ['globalRating', 'rating'], ['globalRating', 'player']]) {
    assert.throws(() => readAnswer(answer(320, (a) => { const t = a[k]; t.cols[t.cols.indexOf(c)] = 'other'; }), NOW), new RegExp('no "' + c + '" column'));
  }
  assert.throws(() => readAnswer(answer(320, (a) => { delete a.globalRating; }), NOW), /list is missing/);
  assert.throws(() => readAnswer('<html>robot check</html>', NOW), /not JSON/);
});

test('a blocked read is tried again; the request names hoopsmatic.com', async () => {
  const f = replies(BLOCKED, OK), w = waits(), r = await read(f, w, () => NOW);
  assert.ok(r.result);
  assert.deepEqual(r.tries, ['HTTP 403', 'ok']);
  assert.deepEqual(w.list, [5]);
  assert.equal(f.seen[0][0], ADDRESS);
  assert.equal(f.seen[0][1].Referer, 'https://hoopsmatic.com/');
});

test('blocked every time, or no answer at all: four tries, no numbers', async () => {
  for (const [reply, why] of [[BLOCKED, 'HTTP 403'], [new Error('no answer'), 'no answer']]) {
    const f = replies(reply), w = waits(), r = await read(f, w, () => NOW);
    assert.equal(r.result, undefined);
    assert.equal(r.why, why);
    assert.equal(f.seen.length, 4);
    assert.deepEqual(w.list, [5, 20, 60]);
  }
});

test('fileFor: same shape as before; "updated" moves only when a number does', () => {
  const r = { gr: { B: 2, A: 1 }, rv: { A: 5 }, good: ago(3) };
  const a = fileFor(r, '2027', null);
  assert.deepEqual(Object.keys(a), ['updated', 'season', 'source', 'gr', 'rv']);
  assert.equal(a.season, '2026-27');
  assert.deepEqual(Object.keys(a.gr), ['A', 'B']);
  assert.equal(a.updated, ago(3));
  assert.equal(fileFor({ ...r, good: ago(0) }, '2027', a).updated, ago(3));
  assert.equal(fileFor({ ...r, good: ago(0), rv: { A: 6 } }, '2027', a).updated, ago(0));
});

const folder = (checked, updated) => {
  const d = mkdtempSync(join(tmpdir(), 'ratings-')), out = join(d, 'ratings.json'), stamp = join(d, 'checked.json');
  if (updated) writeFileSync(out, JSON.stringify({ updated, gr: { Old: 1 }, rv: { Old: 2 } }));
  if (checked) writeFileSync(stamp, JSON.stringify({ checked }));
  return { out, stamp };
};
const go = async (at, reply) => { const lines = []; const code = await run({ ...at, season: '2027', now: () => NOW, log: (l) => lines.push(l), reader: () => read(replies(reply), waits(), () => NOW) }); return { code, line: lines.join('\n') }; };

test('one blocked run: no alert, file and stamp untouched', async () => {
  const at = folder(ago(3), ago(3)), before = [readFileSync(at.out, 'utf8'), readFileSync(at.stamp, 'utf8')];
  const r = await go(at, BLOCKED);
  assert.equal(r.code, 0);
  assert.match(r.line, /^::warning::/);
  assert.deepEqual([readFileSync(at.out, 'utf8'), readFileSync(at.stamp, 'utf8')], before);
});

test('24 hours without a good read: alert, and the file still stays', async () => {
  const at = folder(ago(24), ago(24)), before = readFileSync(at.out, 'utf8');
  for (const reply of [BLOCKED, new Error('no answer'), { status: 200, body: answer(50) }]) {
    const r = await go(at, reply);
    assert.equal(r.code, 1);
    assert.match(r.line, /^::error::/);
    assert.equal(readFileSync(at.out, 'utf8'), before);
  }
  assert.equal(overdue(ago(23.9), NOW), false);
  assert.equal(overdue(undefined, NOW), true);
});

test('a good read without changed numbers counts as refreshed', async () => {
  const at = folder(ago(23), ago(23));
  assert.equal((await go(at, OK)).code, 0);
  const first = readFileSync(at.out, 'utf8');
  writeFileSync(at.stamp, JSON.stringify({ checked: ago(23) }));
  assert.match((await go(at, OK)).line, /unchanged/);
  assert.equal(readFileSync(at.out, 'utf8'), first);
  assert.equal(JSON.parse(readFileSync(at.stamp, 'utf8')).checked, NOW.toISOString());
});

test('no earlier file: a refused answer writes nothing and alerts', async () => {
  const at = folder();
  assert.equal((await go(at, BLOCKED)).code, 1);
  assert.equal(existsSync(at.out), false);
});
