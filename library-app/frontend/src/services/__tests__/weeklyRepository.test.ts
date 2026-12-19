import { listWeeks, loadIssue, parseIssue, resetWeeklyForTests } from '../weeklyRepository';

const issue = (extra: object = {}) =>
  JSON.stringify({
    schema: 1, kind: 'weekly',
    rows: [{ week: '2026-W50', title: 'T', intro: 'i', sample: true, items: [
      { kind: 'repo', title: 'r', url: 'https://example.org/r', source: 's', note: 'n', repoStars: 5, topics: ['a'], linkedTitleIds: ['T1'] },
      { kind: 'news', title: 'bad link', url: 'http://example.org/x', source: 's', note: 'n' },
      { kind: 'news', title: 'n', url: 'https://example.org/n', source: 's', note: 'n' }
    ], ...extra }]
  });

beforeEach(() => resetWeeklyForTests());

it('parses an issue and keeps only https items', () => {
  const i = parseIssue(issue())!;
  expect(i.week).toBe('2026-W50');
  expect(i.sample).toBe(true);
  expect(i.items.map((x) => x.title)).toEqual(['r', 'n']);
  expect(i.items[0]).toMatchObject({ kind: 'repo', repoStars: 5, linkedTitleIds: ['T1'] });
});

it('an empty pack (unpublished issue) is null', () => {
  expect(parseIssue(JSON.stringify({ schema: 1, rows: [] }))).toBeNull();
});

it('loads an issue by week once and returns null when missing', async () => {
  const calls: string[] = [];
  const deps = { loadPack: async (n: string) => (calls.push(n), issue()) };
  expect((await loadIssue('2026-W50', deps))!.title).toBe('T');
  await loadIssue('2026-W50', deps);
  expect(calls).toEqual(['weekly-2026-W50']);
  expect(await loadIssue('2026-W49', { loadPack: async () => { throw new Error('x'); } })).toBeNull();
});

it('lists weeks newest first and survives a failure', async () => {
  expect(await listWeeks({ listWeeks: async () => ['2026-W49', '2026-W50', '2026-W48', '2026-W50'] })).toEqual(['2026-W50', '2026-W49', '2026-W48']);
  expect(await listWeeks({ listWeeks: async () => { throw new Error('offline'); } })).toEqual([]);
});
