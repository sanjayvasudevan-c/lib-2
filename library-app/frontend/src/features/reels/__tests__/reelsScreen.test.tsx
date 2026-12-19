import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { ReelsView } from '../ReelsScreen';
import { resetReelsResumeForTests } from '../../../hooks/useReelsSession';
import { emptyActivity, ReelActivity } from '../../../services/reels/activity';
import { dateKey } from '../../../services/reels/quiet';
import type { ReelCardData } from '../../../services/reels/types';

jest.mock('expo-audio', () => ({ setAudioModeAsync: jest.fn(), createAudioPlayer: jest.fn() }), { virtual: true });

const mockCatalog = {
  getTitle: (id: string) => (id === 'T1' ? { id: 'T1', title: 'Book One', section: 'SH-CS-1', callNo: '005 ONE', authors: [], departments: [], copies: 1, issuable: 1, hasContent: true, acc0: 1, topics: [] } : undefined)
};
jest.mock('../../../hooks/useCatalog', () => ({ useCatalog: () => ({ catalog: mockCatalog, loading: false, error: null }) }));

let mockCards: ReelCardData[] = [];
let mockLimits = { sessionSize: 10, sessionsPerDay: 3, quiet: { start: '00:00', end: '00:01' } };
let mockActivity: ReelActivity;
let mockSound = false;
const mockWrite = jest.fn(async (_a: ReelActivity) => undefined);
const mockWriteSound = jest.fn(async (_b: boolean) => undefined);
jest.mock('../../../services/reels/reelsRepository', () => ({
  loadReels: jest.fn(async () => mockCards),
  loadLimits: jest.fn(async () => mockLimits)
}));
jest.mock('../../../services/reels/activityRepository', () => ({
  readActivity: jest.fn(async () => mockActivity),
  writeActivity: (a: ReelActivity) => mockWrite(a),
  readSoundOn: jest.fn(async () => mockSound),
  writeSoundOn: (b: boolean) => mockWriteSound(b)
}));
const mockSetOn = jest.fn(async (on: boolean, _t?: string) => (on ? 'playing' : 'off'));
const mockAmbient = { setOn: mockSetOn, pause: jest.fn(), resume: jest.fn(async () => 'playing'), tick: jest.fn(), status: jest.fn(() => 'off'), dispose: jest.fn() };
const mockCreateAmbient = jest.fn(() => mockAmbient);
jest.mock('../../../services/reels/ambient', () => ({ createAmbient: () => mockCreateAmbient() }));
jest.mock('../../../services/reels/ambientPlayer', () => ({ createExpoAmbientPlayer: () => ({}) }));
jest.mock('../../../services/reels/ambientSources', () => ({ resolveAmbientSource: jest.fn(async () => null) }));

const hhmm = (offsetMin: number) => {
  const d = new Date(Date.now() + offsetMin * 60000);
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
};
const NOT_QUIET = { start: hhmm(120), end: hhmm(180) };
const QUIET = { start: hhmm(-60), end: hhmm(60) };

const mk = (n: number): ReelCardData[] =>
  Array.from({ length: n }, (_, i) => ({
    id: `r${i}`, type: 'fact', headline: `Headline ${i}`, topics: [`topic-${i}`], titleId: i === 0 ? 'T1' : undefined,
    ...(i === 0 ? { ctaKind: 'title' as const, ctaId: 'T1' } : {})
  }));

beforeEach(() => {
  jest.clearAllMocks();
  resetReelsResumeForTests();
  mockCards = mk(12);
  mockLimits = { sessionSize: 10, sessionsPerDay: 3, quiet: NOT_QUIET };
  mockActivity = emptyActivity(new Date());
  mockSound = false;
});

const ready = async (open = jest.fn()) => {
  await render(<ReelsView open={open} />);
  await screen.findByTestId('reels-list');
  return open;
};

describe('ReelsView session', () => {
  it('shows a pager of 10 cards plus the end card with the swipe props of the master design', async () => {
    await ready();
    const list = screen.getByTestId('reels-list');
    expect(list.props.pagingEnabled).toBe(true);
    expect(list.props.windowSize).toBe(3);
    expect(list.props.decelerationRate).toBe('fast');
    expect(list.props.snapToInterval).toBeGreaterThan(0);
    expect(list.props.data).toHaveLength(11); // 10 cards and the end card
    expect(list.props.data[10].kind).toBe('end');
  });

  it('counts the session once and remembers the shown ids; a view earns nothing', async () => {
    await ready();
    expect(mockWrite).toHaveBeenCalledTimes(1);
    const w = mockWrite.mock.calls[0][0];
    expect(w.sessionsToday).toEqual({ date: dateKey(new Date()), n: 1 });
    expect(w.seenIds).toHaveLength(10);
    expect(w.reelsLearned).toBe(0);
    expect(w.booksOpened).toBe(0);
  });

  it('Learned counts once per card; a second tap changes nothing', async () => {
    await ready();
    const first = screen.getAllByTestId('reel-learned')[0];
    await fireEvent.press(first);
    await fireEvent.press(screen.getAllByTestId('reel-learned')[0]);
    await waitFor(() => expect(mockWrite).toHaveBeenCalledTimes(2));
    expect(mockWrite.mock.calls[1][0].reelsLearned).toBe(1);
    expect(mockWrite).toHaveBeenCalledTimes(2);
  });

  it('Save toggles the saved list', async () => {
    await ready();
    await fireEvent.press(screen.getAllByTestId('reel-save')[0]);
    await waitFor(() => expect(mockWrite).toHaveBeenCalledTimes(2));
    expect(mockWrite.mock.calls[1][0].reelsSaved).toHaveLength(1);
    await fireEvent.press(screen.getAllByTestId('reel-save')[0]);
    await waitFor(() => expect(mockWrite).toHaveBeenCalledTimes(3));
    expect(mockWrite.mock.calls[2][0].reelsSaved).toHaveLength(0);
  });

  it('Open book opens the title screen and counts once per card', async () => {
    mockCards = mk(1);
    const open = await ready();
    const cta = screen.getByTestId('reel-cta');
    await fireEvent.press(cta);
    await fireEvent.press(cta);
    expect(open).toHaveBeenCalledWith('title', { id: 'T1' });
    await waitFor(() => expect(mockWrite).toHaveBeenCalledTimes(2));
    expect(mockWrite.mock.calls[1][0].booksOpened).toBe(1);
  });

  it('coming back from a book resumes the same session without counting another', async () => {
    const view = await render(<ReelsView open={jest.fn()} />);
    await screen.findByTestId('reels-list');
    const ids = screen.getByTestId('reels-list').props.data.map((d: any) => d.kind === 'end' ? 'end' : d.card.id);
    await view.unmount();
    mockActivity = mockWrite.mock.calls[0][0];
    mockWrite.mockClear();
    await render(<ReelsView open={jest.fn()} />);
    await screen.findByTestId('reels-list');
    expect(screen.getByTestId('reels-list').props.data.map((d: any) => d.kind === 'end' ? 'end' : d.card.id)).toEqual(ids);
    expect(mockWrite).not.toHaveBeenCalled();
  });

  it('end card offers to find the books', async () => {
    mockCards = mk(1); // a short session, so the end card is inside the first rendered window
    const open = await ready();
    await fireEvent.press(screen.getByTestId('reel-find-books'));
    expect(open).toHaveBeenCalledWith('search');
  });
});

describe('ReelsView limits', () => {
  it('shows Back tomorrow in quiet hours and starts nothing', async () => {
    mockLimits = { ...mockLimits, quiet: QUIET };
    await render(<ReelsView open={jest.fn()} />);
    expect(await screen.findByTestId('reels-quiet')).toBeTruthy();
    expect(screen.getByText('Back tomorrow')).toBeTruthy();
    expect(mockWrite).not.toHaveBeenCalled();
    expect(screen.queryByTestId('reels-sound')).toBeNull();
  });

  it('stops after the daily number of sessions', async () => {
    mockActivity = { ...emptyActivity(new Date()), sessionsToday: { date: dateKey(new Date()), n: 3 } };
    await render(<ReelsView open={jest.fn()} />);
    expect(await screen.findByTestId('reels-limit')).toBeTruthy();
    expect(mockWrite).not.toHaveBeenCalled();
  });

  it('says so when no reel is published, and offers a retry on a load error', async () => {
    mockCards = [];
    const v = await render(<ReelsView open={jest.fn()} />);
    expect(await screen.findByTestId('reels-empty')).toBeTruthy();
    await v.unmount();
    const repo = require('../../../services/reels/reelsRepository');
    repo.loadReels.mockRejectedValueOnce(new Error('offline'));
    await render(<ReelsView open={jest.fn()} />);
    expect(await screen.findByTestId('reels-error')).toBeTruthy();
    expect(screen.getByTestId('reels-retry')).toBeTruthy();
  });
});

describe('ReelsView sound', () => {
  it('is muted by default: no audio engine is built until the student unmutes', async () => {
    await ready();
    expect(screen.getByText('Sound off')).toBeTruthy();
    expect(mockCreateAmbient).not.toHaveBeenCalled();
    expect(mockSetOn).not.toHaveBeenCalled();
  });

  it('unmute stores the choice and starts the loop; mute stops it', async () => {
    await ready();
    await fireEvent.press(screen.getByTestId('reels-sound'));
    await waitFor(() => expect(screen.getByText('Sound on')).toBeTruthy());
    expect(mockWriteSound).toHaveBeenCalledWith(true);
    expect(mockSetOn).toHaveBeenCalledWith(true, 'soft-pad');
    await fireEvent.press(screen.getByTestId('reels-sound'));
    await waitFor(() => expect(screen.getByText('Sound off')).toBeTruthy());
    expect(mockWriteSound).toHaveBeenLastCalledWith(false);
  });

  it('a saved choice of sound on starts the loop when the screen opens, and leaving disposes the engine', async () => {
    mockSound = true;
    const v = await render(<ReelsView open={jest.fn()} />);
    await screen.findByTestId('reels-list');
    await waitFor(() => expect(mockSetOn).toHaveBeenCalledWith(true, 'soft-pad'));
    await act(async () => { await v.unmount(); });
    expect(mockAmbient.dispose).toHaveBeenCalled();
  });
});
