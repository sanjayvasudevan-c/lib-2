import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, EDITOR, OWNER, renderAt } from './__fixtures__/testkit';

const mockRepo = { counts: jest.fn() };
const mockApi = { packStatus: jest.fn(), publishPending: jest.fn(), removeSamples: jest.fn() };
jest.mock('../../../../services/cms/cmsRepository', () => ({ cmsRepository: { counts: (...a: unknown[]) => mockRepo.counts(...a) } }));
jest.mock('../../../../services/cms/cmsApi', () => ({
  cmsApi: {
    packStatus: (...a: unknown[]) => mockApi.packStatus(...a),
    publishPending: (...a: unknown[]) => mockApi.publishPending(...a),
    removeSamples: (...a: unknown[]) => mockApi.removeSamples(...a)
  }
}));

beforeEach(() => {
  jest.clearAllMocks();
  mockRepo.counts.mockResolvedValue({ draft: 2, published: 5, needs_review: 1 });
  mockApi.packStatus.mockResolvedValue({ packs: { hub: { current: { v: 3 }, history: [] }, catalog: { current: { v: 7 }, history: [] } }, dirty: ['catalog'] });
});
afterEach(() => cleanup());

describe('AdminCmsHome', () => {
  it('admin sees every content tile with counts, pack versions and the admin buttons', async () => {
    const ui = await renderAt({ name: 'home' }, ADMIN);
    for (const t of ['club', 'topic', 'article', 'podcast', 'event', 'titleContent', 'reel', 'roadmap', 'weeklyIssue']) expect(ui.getByTestId(`tile-${t}`)).toBeTruthy();
    await waitFor(() => expect(ui.getAllByText('2 draft, 5 published, 1 to review').length).toBe(9));
    expect(await ui.findByText('Published: hub v3, catalog v7')).toBeTruthy();
    expect(ui.getByText('Waiting to publish: catalog')).toBeTruthy();
    expect(ui.getByTestId('publish-pending')).toBeTruthy();
    expect(ui.getByTestId('remove-samples')).toBeTruthy();
    expect(ui.getByTestId('link-settings')).toBeTruthy();
    expect(ui.getByTestId('link-team')).toBeTruthy();
  });

  it('editor has the tiles and import but no admin-only controls', async () => {
    const ui = await renderAt({ name: 'home' }, EDITOR);
    expect(ui.getByTestId('tile-reel')).toBeTruthy();
    expect(ui.getByTestId('link-import')).toBeTruthy();
    for (const id of ['publish-pending', 'remove-samples', 'link-settings', 'link-team', 'link-packs']) expect(ui.queryByTestId(id)).toBeNull();
  });

  it('a club owner sees only the three post tiles and no pack or import controls, and makes no pack call', async () => {
    const ui = await renderAt({ name: 'home' }, OWNER);
    expect(ui.getByTestId('tile-article')).toBeTruthy();
    expect(ui.getByTestId('tile-podcast')).toBeTruthy();
    expect(ui.getByTestId('tile-event')).toBeTruthy();
    for (const t of ['club', 'topic', 'titleContent', 'reel', 'roadmap', 'weeklyIssue']) expect(ui.queryByTestId(`tile-${t}`)).toBeNull();
    expect(ui.queryByTestId('link-import')).toBeNull();
    expect(ui.queryByTestId('pack-line')).toBeNull();
    expect(mockApi.packStatus).not.toHaveBeenCalled();
  });

  it('remove sample content needs a confirm step and can be cancelled', async () => {
    mockApi.removeSamples.mockResolvedValue({ archived: 4 });
    const ui = await renderAt({ name: 'home' }, ADMIN);
    await fireEvent.press(ui.getByTestId('remove-samples'));
    expect(mockApi.removeSamples).not.toHaveBeenCalled();
    await fireEvent.press(ui.getByTestId('cancel-remove-samples'));
    expect(ui.getByTestId('remove-samples')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('remove-samples'));
    await fireEvent.press(ui.getByTestId('confirm-remove-samples'));
    expect(await ui.findByText('Removed 4 sample item(s).')).toBeTruthy();
    expect(mockApi.removeSamples).toHaveBeenCalledTimes(1);
  });

  it('publish all pending reports what it did and shows server errors in words', async () => {
    mockApi.publishPending.mockResolvedValueOnce({ published: [{ name: 'catalog', v: 8 }] }).mockRejectedValueOnce(Object.assign(new Error('x'), { code: 'storage_not_configured' }));
    const ui = await renderAt({ name: 'home' }, ADMIN);
    await fireEvent.press(ui.getByTestId('publish-pending'));
    expect(await ui.findByText('Published 1 pack(s).')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('publish-pending'));
    expect(await ui.findByText('Pack storage is not set up on this server.')).toBeTruthy();
  });

  it('a tile opens the list for that type', async () => {
    const ui = await renderAt({ name: 'home' }, ADMIN);
    mockRepo.counts.mockResolvedValue({ draft: 0, published: 0, needs_review: 0 });
    await fireEvent.press(ui.getByTestId('tile-article'));
    expect(await ui.findByTestId('list-new')).toBeTruthy();
  });
});
