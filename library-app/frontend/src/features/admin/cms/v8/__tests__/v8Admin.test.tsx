import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { Share } from 'react-native';
import { ADMIN, EDITOR, renderAt } from '../../__tests__/__fixtures__/testkit';
import { insightsCsv, requestsCsv, toCsv } from '../../../../../services/roadmapAdminApi';

const mockApi = { listAllRequests: jest.fn(), setRequestStatus: jest.fn(), getInsights: jest.fn(), recomputeRoadmaps: jest.fn() };
jest.mock('../../../../../services/roadmapAdminApi', () => ({
  ...jest.requireActual('../../../../../services/roadmapAdminApi'),
  listAllRequests: (...a: unknown[]) => mockApi.listAllRequests(...a),
  setRequestStatus: (...a: unknown[]) => mockApi.setRequestStatus(...a),
  getInsights: (...a: unknown[]) => mockApi.getInsights(...a),
  recomputeRoadmaps: (...a: unknown[]) => mockApi.recomputeRoadmaps(...a)
}));
jest.mock('../../../../../services/cms/cmsRepository', () => ({ cmsRepository: { counts: jest.fn().mockResolvedValue({ draft: 0, published: 0, needs_review: 0 }) } }));
jest.mock('../../../../../services/cms/cmsApi', () => ({ cmsApi: { packStatus: jest.fn().mockResolvedValue({ packs: {}, dirty: [] }) } }));

const req = (id: string, o: Record<string, unknown> = {}) => ({ id, title: `Book ${id}`, status: 'open', voteCount: 2, ...o });
const INSIGHTS = {
  weeks: ['2026-W50'], misses: [{ term: 'rust', count: 7 }], notHeld: [{ term: 'kubernetes', count: 3 }],
  roadmapGaps: [{ roadmap: 'DevOps', roadmapId: 'devops', stage: 'Git', stageId: 'git', coverage: 'none', topics: ['git'] }],
  requests: { total: 4, byStatus: { open: 3, ordered: 1 } }
};
beforeEach(() => { jest.clearAllMocks(); mockApi.listAllRequests.mockResolvedValue([req('a', { voteCount: 5 }), req('b', { status: 'ordered', adminNote: 'on order' })]); mockApi.getInsights.mockResolvedValue(INSIGHTS); });
afterEach(() => cleanup());

describe('home links', () => {
  it('admin sees both links and they open the screens', async () => {
    const ui = await renderAt({ name: 'home' }, ADMIN);
    expect(ui.getByTestId('link-insights')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('link-requests'));
    expect(await ui.findByTestId('request-a')).toBeTruthy();
  });
  it('editor sees neither', async () => {
    const ed = await renderAt({ name: 'home' }, EDITOR);
    expect(ed.queryByTestId('link-requests')).toBeNull();
    expect(ed.queryByTestId('link-insights')).toBeNull();
  });
});

describe('RequestsAdmin', () => {
  it('lists open requests by default, filters by status and changes a status with a note', async () => {
    mockApi.setRequestStatus.mockResolvedValue({ id: 'a', status: 'ordered', adminNote: 'PO sent' });
    const ui = await renderAt({ name: 'requestsAdmin' });
    expect(await ui.findByText('Book a')).toBeTruthy();
    expect(ui.queryByText('Book b')).toBeNull();
    await fireEvent.press(ui.getByTestId('filter-all'));
    expect(ui.getByText('Book b')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('edit-a'));
    await fireEvent.press(ui.getByTestId('set-ordered'));
    await fireEvent.changeText(ui.getByTestId('request-note'), ' PO sent ');
    await fireEvent.press(ui.getByTestId('request-save'));
    expect(mockApi.setRequestStatus).toHaveBeenCalledWith('a', 'ordered', 'PO sent');
    expect(await ui.findByText('Saved: Book a is now ordered.')).toBeTruthy();
  });
  it('shows a server refusal', async () => {
    mockApi.setRequestStatus.mockRejectedValue({ code: 'admin_required' });
    const ui = await renderAt({ name: 'requestsAdmin' });
    await fireEvent.press(await ui.findByTestId('edit-a'));
    await fireEvent.press(ui.getByTestId('request-save'));
    expect(await ui.findByText('Only an admin can do this.')).toBeTruthy();
  });
  it('shares the visible requests as CSV', async () => {
    const share = jest.spyOn(Share, 'share').mockResolvedValue({ action: 'sharedAction', activityType: undefined });
    const ui = await renderAt({ name: 'requestsAdmin' });
    await fireEvent.press(await ui.findByTestId('requests-csv'));
    expect(share.mock.calls[0][0].message).toMatch(/^title,author,topic,votes,status,note\nBook a,,,5,open,/);
  });
});

describe('InsightsScreen', () => {
  it('shows misses, not-held, gaps and request totals', async () => {
    const ui = await renderAt({ name: 'insights' });
    expect(await ui.findByText('rust: 7')).toBeTruthy();
    expect(ui.getByText('kubernetes: 3')).toBeTruthy();
    expect(ui.getByTestId('gap-devops-git').props.children).toBe('DevOps / Git: none');
    expect(ui.getByTestId('insights-requests').props.children).toBe('4 total. 3 open, 1 ordered');
    await fireEvent.press(ui.getByTestId('weeks-4'));
    await waitFor(() => expect(mockApi.getInsights).toHaveBeenLastCalledWith(4));
  });
  it('recompute reports what changed and reloads', async () => {
    mockApi.recomputeRoadmaps.mockResolvedValue({ changed: 2, roadmaps: [{ id: 'a', gaps: [], stages: [] }, { id: 'b', gaps: [], stages: [] }, { id: 'c', gaps: [], stages: [] }] });
    const ui = await renderAt({ name: 'insights' });
    await fireEvent.press(await ui.findByTestId('recompute'));
    expect(await ui.findByText(/Recomputed 3 roadmap\(s\); 2 changed/)).toBeTruthy();
    expect(mockApi.getInsights).toHaveBeenCalledTimes(2);
  });
  it('says so when the catalog pack is missing', async () => {
    mockApi.recomputeRoadmaps.mockResolvedValue({ skipped: 'catalog_pack_missing', roadmaps: [] });
    const ui = await renderAt({ name: 'insights' });
    await fireEvent.press(await ui.findByTestId('recompute'));
    expect(await ui.findByText(/publish the catalog pack first/)).toBeTruthy();
  });
});

describe('csv', () => {
  it('quotes commas and quotes, and defuses spreadsheet formulas', () => {
    expect(toCsv(['a', 'b'], [['x,y', 'say "hi"'], ['=SUM(A1)', '+1']])).toBe('a,b\n"x,y","say ""hi"""\n\'=SUM(A1),\'+1');
    expect(requestsCsv([req('a') as any])).toContain('Book a,,,2,open,');
    expect(insightsCsv(INSIGHTS as any)).toContain('search_miss,rust,7,');
    expect(insightsCsv(INSIGHTS as any)).toContain('roadmap_gap,Git,,DevOps: none');
  });
});
