import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react-native';
import { RoadmapsList } from '../RoadmapsList';
import { RoadmapScreen } from '../RoadmapScreen';
import { AddStageSheet } from '../AddStageSheet';
import { indexOf, CatalogTitle } from '../../../services/catalogRepository';
import { decodeRoadmap } from '../../../services/roadmapRepository';
import * as repo from '../../../services/roadmapRepository';
import * as reqRepo from '../../../services/requestRepository';

jest.mock('../../../services/availabilityRepository', () => ({
  getAvailability: jest.fn().mockResolvedValue({ counts: { T1: 0, T2: 3 }, backOn: { T1: '2026-12-20' } })
}));
jest.mock('../../../services/roadmapRepository', () => ({
  ...jest.requireActual('../../../services/roadmapRepository'),
  loadRoadmaps: jest.fn(), getProgress: jest.fn(), setStageStatus: jest.fn(), addCustomStage: jest.fn()
}));
jest.mock('../../../services/requestRepository', () => ({
  ...jest.requireActual('../../../services/requestRepository'),
  createRequest: jest.fn()
}));
const r = repo as jest.Mocked<typeof repo>;
const q = reqRepo as jest.Mocked<typeof reqRepo>;

const title = (id: string, name: string, extra: Partial<CatalogTitle> = {}): CatalogTitle => ({
  id, title: name, authors: ['A'], year: 2010, departments: ['CSE'], copies: 3, issuable: 2, hasContent: false, acc0: 1, section: 'S', topics: [], ...extra
});
const mockCatalog = indexOf([title('T1', 'Linux Basics'), title('T2', 'Pinned Book')], ['CSE']);
jest.mock('../../../hooks/useCatalog', () => ({ useCatalog: () => ({ catalog: mockCatalog, loading: false, error: null }) }));

const RM = decodeRoadmap({
  id: 'devops', title: 'DevOps', summary: 'Ops path', level: 'Beginner', estWeeks: 20, sample: true, stages: [
    { id: 'linux', title: 'Linux', topics: ['linux'], coverage: 'dated', suggestedTitleIds: ['T1'], pinnedTitleIds: ['T2'], freeResources: [{ label: 'Linux guide', url: 'https://example.org/l' }] },
    { id: 'git', title: 'Git', topics: ['git'], coverage: 'none', suggestedTitleIds: [], freeResources: [{ label: 'Pro Git', url: 'https://git-scm.com/book' }] },
    { id: 'os', title: 'OS', topics: ['os'], coverage: 'good', suggestedTitleIds: ['T2'] }
  ]
})!;

beforeEach(() => {
  jest.clearAllMocks();
  r.loadRoadmaps.mockResolvedValue([RM]);
  r.getProgress.mockResolvedValue({ status: {}, custom: [] });
  r.setStageStatus.mockResolvedValue();
});

describe('RoadmapsList', () => {
  it('lists roadmaps with level, weeks, stage count and a Sample tag; tap opens', async () => {
    const onOpen = jest.fn();
    await render(<RoadmapsList onOpen={onOpen} />);
    expect(await screen.findByText('DevOps')).toBeTruthy();
    expect(screen.getByText('Beginner · 20 weeks · 3 stages · Sample')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('roadmap-devops'));
    expect(onOpen).toHaveBeenCalledWith('devops');
  });
  it('shows an error with retry when the pack cannot load, and an empty state', async () => {
    r.loadRoadmaps.mockRejectedValueOnce(new Error('x'));
    await render(<RoadmapsList onOpen={jest.fn()} />);
    expect(await screen.findByTestId('roadmaps-error')).toBeTruthy();
    r.loadRoadmaps.mockResolvedValueOnce([]);
    await fireEvent.press(screen.getByTestId('roadmaps-retry'));
    expect(await screen.findByTestId('roadmaps-empty')).toBeTruthy();
  });
});

describe('RoadmapScreen', () => {
  it('shows stages with coverage, books (pinned first) with live availability and free guides for gaps', async () => {
    await render(<RoadmapScreen id="devops" />);
    expect(await screen.findByText('1. Linux')).toBeTruthy();
    expect(screen.getByTestId('coverage-linux').props.children).toBe('Dated: old editions');
    expect(screen.getByTestId('coverage-git').props.children).toBe('Not in the library');
    await waitFor(() => expect(screen.getByText(/none now, back 2026-12-20/)).toBeTruthy());
    expect(screen.getAllByText(/3 of 3 on the shelf/).length).toBeGreaterThan(0);
    expect(screen.getByText('Linux guide')).toBeTruthy();
    expect(screen.getByText('Pro Git')).toBeTruthy();
    expect(screen.queryByTestId('request-os')).toBeNull(); // a well covered stage has no request button
    expect(screen.getByTestId('request-git')).toBeTruthy();
  });

  it('a book opens the title screen through the host callback', async () => {
    const onOpenTitle = jest.fn();
    await render(<RoadmapScreen id="devops" onOpenTitle={onOpenTitle} />);
    await fireEvent.press(await screen.findByTestId('book-linux-T1'));
    expect(onOpenTitle).toHaveBeenCalledWith('T1');
  });

  it('cycles a stage todo, doing, done, updates the count and saves each step', async () => {
    await render(<RoadmapScreen id="devops" />);
    expect(await screen.findByText('0 of 3 stages done')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('status-os'));
    await fireEvent.press(screen.getByTestId('status-os'));
    expect(await screen.findByText('1 of 3 stages done')).toBeTruthy();
    expect(r.setStageStatus.mock.calls.map((c) => c.slice(0, 3))).toEqual([['devops', 'os', 'doing'], ['devops', 'os', 'done']]);
  });

  it('rolls the status back and says so when saving fails', async () => {
    r.setStageStatus.mockRejectedValueOnce(new Error('x'));
    await render(<RoadmapScreen id="devops" />);
    await fireEvent.press(await screen.findByTestId('status-os'));
    expect(await screen.findByTestId('roadmap-note')).toBeTruthy();
    expect(screen.getByText('0 of 3 stages done')).toBeTruthy();
  });

  it('shows the student own stages in place and a gap request pre-fills the stage name and stage ref', async () => {
    r.getProgress.mockResolvedValue({ status: { c1: 'done' }, custom: [{ id: 'c1', title: 'Rust', afterStageId: 'linux', topics: [], suggestedTitleIds: [], coverage: 'none', freeResources: [] }] });
    q.createRequest.mockResolvedValue({ id: 'q1', duplicate: false, voteCount: 1 });
    await render(<RoadmapScreen id="devops" />);
    expect(await screen.findByText('2. Rust (mine)')).toBeTruthy();
    expect(screen.getByText('1 of 4 stages done')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('request-git'));
    expect(screen.getByTestId('request-title').props.value).toBe('Git');
    await fireEvent.press(screen.getByTestId('request-submit'));
    expect(q.createRequest).toHaveBeenCalledWith({ title: 'Git', topic: 'git', roadmapStageRef: 'devops/git' });
    expect(await screen.findByText('Request sent. Thank you.')).toBeTruthy();
  });

  it('says when the roadmap is not published', async () => {
    await render(<RoadmapScreen id="nope" onBack={jest.fn()} />);
    expect(await screen.findByTestId('roadmap-missing')).toBeTruthy();
  });
});

describe('AddStageSheet', () => {
  const rows = repo.mergeStages(RM.stages, []);
  const result = (over: Partial<repo.CustomStageResult> = {}): repo.CustomStageResult => ({
    stage: { id: 'c-1', title: 'Rust', afterStageId: 'git', topics: ['rust'], suggestedTitleIds: [], coverage: 'none', freeResources: [{ label: 'Rust book', url: 'https://doc.rust-lang.org/book/' }] },
    books: [], request: { title: 'Rust', topic: 'rust', roadmapStageRef: 'devops/c-1' }, ...over
  });

  it('adds a stage after the picked one, shows the outcome and offers a request for a gap', async () => {
    const onAdd = jest.fn().mockResolvedValue(result());
    await render(<AddStageSheet stages={rows} customCount={1} onAdd={onAdd} onClose={jest.fn()} />);
    expect(screen.getByText('Only you can see it. 1 of 5 used.')).toBeTruthy();
    await fireEvent.changeText(screen.getByTestId('add-stage-title'), '  Rust ');
    await fireEvent.press(screen.getByTestId('after-git'));
    await fireEvent.press(screen.getByTestId('add-stage-submit'));
    expect(onAdd).toHaveBeenCalledWith('Rust', 'git');
    expect(await screen.findByText(/Added "Rust"\. Not in the library\./)).toBeTruthy();
    expect(screen.getByText('Rust book')).toBeTruthy();
    expect(screen.getByTestId('add-stage-request')).toBeTruthy();
  });

  it('disables Add at 5 stages and never calls the server', async () => {
    const onAdd = jest.fn();
    await render(<AddStageSheet stages={rows} customCount={5} onAdd={onAdd} onClose={jest.fn()} />);
    expect(screen.getByTestId('add-stage-full')).toBeTruthy();
    await fireEvent.changeText(screen.getByTestId('add-stage-title'), 'Rust');
    await fireEvent.press(screen.getByTestId('add-stage-submit'));
    expect(onAdd).not.toHaveBeenCalled();
  });

  it('shows the server refusal in plain words', async () => {
    const onAdd = jest.fn().mockRejectedValue({ code: 'rate_limited' });
    await render(<AddStageSheet stages={rows} customCount={0} onAdd={onAdd} onClose={jest.fn()} />);
    await fireEvent.changeText(screen.getByTestId('add-stage-title'), 'Rust');
    await fireEvent.press(screen.getByTestId('add-stage-submit'));
    expect((await screen.findByTestId('add-stage-error')).props.children).toMatch(/Too many tries/);
  });
});
