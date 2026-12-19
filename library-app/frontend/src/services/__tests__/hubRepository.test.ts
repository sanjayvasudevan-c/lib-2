import { listenLabel, loadHub, parseHub, postsOf, resetHubForTests, sortEvents } from '../hubRepository';

const pack = (rows: unknown[]) => JSON.stringify({ schema: 1, kind: 'hub', rows });
const ROWS = [
  { kind: 'club', id: 'c2', name: 'B Club', description: 'd', order: 2, links: [{ label: 'x', url: 'javascript:alert(1)' }, { label: 'ok', url: 'https://example.org/a' }] },
  { kind: 'club', id: 'c1', name: 'A Club', description: 'd', order: 1, sample: true },
  { kind: 'article', id: 'a1', clubId: 'c1', title: 'Art', excerpt: 'e', body: '# H', topics: ['linux-unix'], linkedTitleIds: ['T1'] },
  { kind: 'podcast', id: 'p1', clubId: 'c1', title: 'Pod', excerpt: 'e', showNotes: 'n', audioUrl: 'http://insecure.example.org/x' },
  { kind: 'event', id: 'e1', clubId: 'c2', title: 'Ev', eventAt: '2099-01-01T10:00:00Z' },
  { kind: 'event', id: 'e0', clubId: 'c2', title: 'Old', eventAt: '2000-01-01T10:00:00Z' },
  { kind: 'mystery', id: 'z' },
  { id: '' }
];

beforeEach(() => resetHubForTests());

it('parses clubs sorted by order, drops unsafe links and unknown rows', () => {
  const hub = parseHub(pack(ROWS));
  expect(hub.clubs.map((c) => c.id)).toEqual(['c1', 'c2']);
  expect(hub.clubs[0].sample).toBe(true);
  expect(hub.clubs[1].links).toEqual([{ label: 'ok', url: 'https://example.org/a' }]);
  expect(hub.posts).toHaveLength(4);
  expect(hub.posts.find((p) => p.id === 'p1')!.audioUrl).toBeUndefined();
});

it('filters posts by kind and club', () => {
  const hub = parseHub(pack(ROWS));
  expect(postsOf(hub, 'article').map((p) => p.id)).toEqual(['a1']);
  expect(postsOf(hub, 'event', 'c1')).toEqual([]);
});

it('splits events into upcoming and past', () => {
  const ev = sortEvents(parseHub(pack(ROWS)).posts.filter((p) => p.kind === 'event'), new Date('2026-12-12'));
  expect(ev.upcoming.map((e) => e.id)).toEqual(['e1']);
  expect(ev.past.map((e) => e.id)).toEqual(['e0']);
});

it('names the external listen link by host', () => {
  expect(listenLabel('https://open.spotify.com/episode/1')).toBe('Listen on Spotify');
  expect(listenLabel('https://youtu.be/x')).toBe('Listen on YouTube');
  expect(listenLabel('https://example.org/p')).toBe('Listen on example.org');
});

it('loads the pack once and gives an empty hub when it is not published', async () => {
  const calls: string[] = [];
  const ok = { loadPack: async (n: string) => (calls.push(n), pack(ROWS)) };
  await loadHub(ok);
  await loadHub(ok);
  expect(calls).toEqual(['hub']);
  resetHubForTests();
  expect(await loadHub({ loadPack: async () => { throw new Error('not published'); } })).toEqual({ clubs: [], posts: [] });
  resetHubForTests();
  expect(await loadHub({ loadPack: async () => '{"schema":2}' })).toEqual({ clubs: [], posts: [] });
});
