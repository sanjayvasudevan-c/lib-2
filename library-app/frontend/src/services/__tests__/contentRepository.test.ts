import { getTitleContent, getTopicNames, resetContentForTests } from '../contentRepository';

const pack = (kind: string, rows: unknown[]) => JSON.stringify({ schema: 1, kind, rows });
const PACKS: Record<string, string> = {
  content: pack('content', [
    { titleId: 'T1', summary: 'S1', hook: 'H1', bestFor: 'B1', keyTopics: ['pointers'], difficulty: 'Beginner' },
    { titleId: 'T2', summary: 'S2' }
  ]),
  chapters: pack('chapters', [{ titleId: 'T1', chapters: ['1. Intro', '2. Types'] }]),
  topics: pack('topics', [{ slug: 'c-programming', name: 'C programming' }])
};
const loader = (calls: string[] = [], missing: string[] = []) => async (name: string) => {
  calls.push(name);
  if (missing.includes(name) || !(name in PACKS)) throw new Error('not published');
  return PACKS[name];
};

beforeEach(() => resetContentForTests());

it('full coverage: summary and chapters from the packs', async () => {
  const c = await getTitleContent('T1', { loadPack: loader() });
  expect(c).toMatchObject({ summary: 'S1', hook: 'H1', bestFor: 'B1', keyTopics: ['pointers'], difficulty: 'Beginner', coverage: 'full' });
  expect(c.chapters).toEqual(['1. Intro', '2. Types']);
});

it('summary only when the title has no chapter list', async () => {
  const c = await getTitleContent('T2', { loadPack: loader() });
  expect(c.coverage).toBe('summary');
  expect(c.chapters).toEqual([]);
});

it('catalog only when the title has no content row, and the chapters pack is not downloaded', async () => {
  const calls: string[] = [];
  const c = await getTitleContent('T9', { loadPack: loader(calls) });
  expect(c).toEqual({ chapters: [], coverage: 'catalog' });
  expect(calls).toEqual(['content']);
});

it('a missing content pack degrades to catalog only instead of throwing', async () => {
  expect((await getTitleContent('T1', { loadPack: loader([], ['content']) })).coverage).toBe('catalog');
});

it('a missing chapters pack degrades to summary only', async () => {
  const c = await getTitleContent('T1', { loadPack: loader([], ['chapters']) });
  expect(c.coverage).toBe('summary');
  expect(c.summary).toBe('S1');
});

it('packs are parsed once per app run', async () => {
  const calls: string[] = [];
  const deps = { loadPack: loader(calls) };
  await getTitleContent('T1', deps);
  await getTitleContent('T2', deps);
  expect(calls.filter((n) => n === 'content')).toHaveLength(1);
});

it('topic names come from the topics pack and are empty when it is missing', async () => {
  expect(await getTopicNames({ loadPack: loader() })).toEqual({ 'c-programming': 'C programming' });
  resetContentForTests();
  expect(await getTopicNames({ loadPack: loader([], ['topics']) })).toEqual({});
});
