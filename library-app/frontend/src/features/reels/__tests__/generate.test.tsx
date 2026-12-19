import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { reelSpec } from '../../../cms/specs/reel';
import { validate } from '../../../cms/validate';
import { availableSources, clip, draftsFromBooks, reelFromBook } from '../../../services/reels/generate';
import { GenerateFromBook } from '../GenerateFromBook';

const mockSearch = jest.fn(() => [{ id: 'T1326', title: 'Operating System Concepts', topics: ['operating-systems'] }]);
jest.mock('../../../hooks/useCatalog', () => ({ useCatalog: () => ({ catalog: { search: mockSearch } }) }));
const mockGetDoc = jest.fn();
jest.mock('../../../services/cms/cmsRepository', () => ({ cmsRepository: { getDoc: (...a: unknown[]) => mockGetDoc(...a) } }));
jest.mock('../../../services/contentRepository', () => ({ getTitleContent: jest.fn(async () => ({ chapters: [], coverage: 'catalog' })) }));

const BOOK = {
  summary: 'A big book about operating systems. It covers processes, memory and files in depth.',
  hook: 'Your laptop runs hundreds of programs on a handful of cores — this book reveals the juggling act behind it.',
  hotspots: [{ concept: 'Deadlock: four cars at a four-way stop, each waiting for the other', angle: 'Act out the four Coffman conditions with four friends and four pens, then break one condition to escape.' }],
  facts: ["The book is nicknamed the 'dinosaur book' because its covers have featured dinosaurs for many editions."]
};
const ctx = { titleIds: new Set(['T1326']) };
const issues = (d: Record<string, unknown>) => validate(reelSpec, d, ctx);

describe('reel generator', () => {
  it('builds a valid hook, concept and fact draft from the book content', () => {
    for (const source of ['hook', 'hotspot', 'fact'] as const) {
      const d = reelFromBook('T1326', BOOK, { source, topics: ['operating-systems'] })!;
      expect(d.titleId).toBe('T1326');
      expect(d.ctaId).toBe('T1326');
      expect(issues(d)).toEqual([]);
    }
  });

  it('respects the headline and body limits and cuts at a word', () => {
    const d = reelFromBook('T1326', { hook: 'word '.repeat(60) }, { topics: ['x'] })!;
    expect((d.headline as string).length).toBeLessThanOrEqual(90);
    expect(clip('a'.repeat(300), 50).length).toBeLessThanOrEqual(50);
    expect(clip('short', 50)).toBe('short');
  });

  it('knows what a book can feed and returns null when it has nothing', () => {
    expect(availableSources(BOOK)).toEqual(['hook', 'hotspot', 'fact']);
    expect(availableSources({})).toEqual([]);
    expect(reelFromBook('T1', {})).toBeNull();
    expect(reelFromBook('T1', { hook: 'h' }, { source: 'fact' })).toBeNull();
  });

  it('makes one draft per selected book and skips empty ones', () => {
    const d = draftsFromBooks([{ titleId: 'T1326', content: BOOK, topics: ['operating-systems'] }, { titleId: 'T2', content: {} }]);
    expect(d).toHaveLength(1);
    expect(d[0].type).toBe('hook');
  });

  it('leaves topics empty for the admin when the book has none (the spec then asks for one)', () => {
    const d = reelFromBook('T1326', BOOK)!;
    expect(issues(d).map((i) => i.field)).toContain('topics');
  });
});

describe('GenerateFromBook panel', () => {
  it('search, pick a book, press a source: the editor gets the draft', async () => {
    mockGetDoc.mockResolvedValue({ id: 'T1326', status: 'published', version: 1, updatedAt: 'x', ...BOOK });
    const onDraft = jest.fn();
    await render(<GenerateFromBook onDraft={onDraft} />);
    await fireEvent.changeText(screen.getByTestId('reel-generate-search'), 'operating');
    await fireEvent.press(screen.getByTestId('reel-generate-hit-T1326'));
    await waitFor(() => expect(screen.getByTestId('reel-generate-fact')).toBeTruthy());
    await fireEvent.press(screen.getByTestId('reel-generate-fact'));
    expect(onDraft).toHaveBeenCalledTimes(1);
    expect(onDraft.mock.calls[0][0]).toMatchObject({ type: 'fact', titleId: 'T1326', topics: ['operating-systems'] });
  });

  it('tells the admin when the book has no content yet', async () => {
    mockGetDoc.mockResolvedValue(null);
    await render(<GenerateFromBook onDraft={jest.fn()} />);
    await fireEvent.changeText(screen.getByTestId('reel-generate-search'), 'operating');
    await fireEvent.press(screen.getByTestId('reel-generate-hit-T1326'));
    expect(await screen.findByText(/no hook, hotspot or fact yet/)).toBeTruthy();
  });
});

describe('admin preview', () => {
  it('PREVIEWS.reel is the student card', async () => {
    const { PREVIEWS } = require('../../admin/cms/PreviewModal');
    const { ReelPreview } = require('../ReelPreview');
    expect(PREVIEWS.reel).toBe(ReelPreview);
    await render(<ReelPreview value={{ type: 'quiz', headline: 'h', front: 'Q?', back: 'A', topics: ['x'] }} />);
    expect(screen.getByText('Q?')).toBeTruthy();
    await render(<ReelPreview value={{}} />);
  });
});
