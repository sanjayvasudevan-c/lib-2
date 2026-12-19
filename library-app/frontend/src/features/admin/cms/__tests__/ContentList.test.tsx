import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, OWNER, doc, renderAt } from './__fixtures__/testkit';

const mockRepo = { listPage: jest.fn() };
const mockApi = { publish: jest.fn(), unpublish: jest.fn(), approve: jest.fn() };
jest.mock('../../../../services/cms/cmsRepository', () => ({ cmsRepository: { listPage: (...a: unknown[]) => mockRepo.listPage(...a) } }));
jest.mock('../../../../services/cms/cmsApi', () => ({
  cmsApi: {
    publish: (...a: unknown[]) => mockApi.publish(...a),
    unpublish: (...a: unknown[]) => mockApi.unpublish(...a),
    approve: (...a: unknown[]) => mockApi.approve(...a)
  }
}));

const start = (session = ADMIN) => renderAt({ name: 'list', params: { type: 'article' } }, session);

beforeEach(() => {
  jest.clearAllMocks();
  mockRepo.listPage.mockResolvedValue({ items: [], next: null });
});
afterEach(() => cleanup());

describe('ContentListScreen', () => {
  it('pages with Load more and appends the next page', async () => {
    mockRepo.listPage
      .mockResolvedValueOnce({ items: [doc('a'), doc('b')], next: 'cursor1' })
      .mockResolvedValueOnce({ items: [doc('c')], next: null });
    const ui = await start();
    expect(await ui.findByText('Doc a')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('load-more'));
    expect(await ui.findByText('Doc c')).toBeTruthy();
    expect(ui.getByText('Doc a')).toBeTruthy();
    expect(mockRepo.listPage).toHaveBeenLastCalledWith('article', expect.objectContaining({ after: 'cursor1' }));
    expect(ui.queryByTestId('load-more')).toBeNull();
  });

  it('filter chips query by status', async () => {
    const ui = await start();
    await waitFor(() => expect(mockRepo.listPage).toHaveBeenCalledTimes(1));
    await fireEvent.press(ui.getByTestId('filter-published'));
    await waitFor(() => expect(mockRepo.listPage).toHaveBeenLastCalledWith('article', expect.objectContaining({ status: 'published' })));
    await fireEvent.press(ui.getByTestId('filter-all'));
    await waitFor(() => expect(mockRepo.listPage).toHaveBeenLastCalledWith('article', expect.objectContaining({ status: undefined })));
  });

  it('shows Sample, Changed since publish and Scheduled badges', async () => {
    mockRepo.listPage.mockResolvedValue({
      items: [
        doc('s', { isMock: true }),
        doc('p', { status: 'published', publishedAt: '2026-11-01T00:00:00.000Z', updatedAt: '2026-12-01T00:00:00.000Z' }),
        doc('q', { status: 'published', publishedAt: '2026-12-02T00:00:00.000Z', updatedAt: '2026-12-01T00:00:00.000Z' }),
        doc('d', { publishAt: '2027-01-01T00:00:00Z' })
      ],
      next: null
    });
    const ui = await start();
    expect(await ui.findByText('Sample')).toBeTruthy();
    expect(ui.getAllByText('Changed since publish')).toHaveLength(1);
    expect(ui.getByText('Scheduled 2027-01-01T00:00:00Z')).toBeTruthy();
  });

  it('Publish calls the API once, refreshes, and ignores a double tap', async () => {
    mockRepo.listPage.mockResolvedValue({ items: [doc('a')], next: null });
    let release: () => void = () => undefined;
    mockApi.publish.mockImplementation(() => new Promise<void>((r) => (release = r)));
    const ui = await start();
    await ui.findByText('Doc a');
    await fireEvent.press(ui.getByTestId('publish-a'));
    await fireEvent.press(ui.getByTestId('publish-a'));
    expect(mockApi.publish).toHaveBeenCalledTimes(1);
    expect(mockApi.publish).toHaveBeenCalledWith('article', 'a');
    release();
    expect(await ui.findByText('Published.')).toBeTruthy();
    expect(mockRepo.listPage).toHaveBeenCalledTimes(2);
  });

  it('a failed publish says why, naming the fields', async () => {
    mockRepo.listPage.mockResolvedValue({ items: [doc('a')], next: null });
    mockApi.publish.mockRejectedValue(Object.assign(new Error('x'), { code: 'content_invalid', issues: [['excerpt', 'required']] }));
    const ui = await start();
    await ui.findByText('Doc a');
    await fireEvent.press(ui.getByTestId('publish-a'));
    expect(await ui.findByText('Some fields need fixing. excerpt')).toBeTruthy();
  });

  it('Approve selected sends the chosen ids from the Needs review filter', async () => {
    mockRepo.listPage.mockResolvedValue({ items: [doc('a', { status: 'needs_review' }), doc('b', { status: 'needs_review' }), doc('c', { status: 'needs_review' })], next: null });
    mockApi.approve.mockResolvedValue({ results: [] });
    const ui = await start();
    await fireEvent.press(ui.getByTestId('filter-needs_review'));
    await ui.findByText('Doc a');
    expect(ui.getByTestId('approve-selected').props.accessibilityState?.disabled ?? ui.getByTestId('approve-selected').props.disabled).toBeTruthy();
    await fireEvent.press(ui.getByTestId('select-a'));
    await fireEvent.press(ui.getByTestId('select-c'));
    await fireEvent.press(ui.getByTestId('approve-selected'));
    expect(mockApi.approve).toHaveBeenCalledWith('article', ['a', 'c']);
    expect(await ui.findByText('Approved 2.')).toBeTruthy();
  });

  it('unpublish is offered for published items and archived items get no publish button', async () => {
    mockRepo.listPage.mockResolvedValue({ items: [doc('a', { status: 'published' }), doc('z', { status: 'archived' })], next: null });
    const ui = await start();
    await ui.findByText('Doc a');
    expect(ui.getByTestId('unpublish-a')).toBeTruthy();
    expect(ui.queryByTestId('publish-z')).toBeNull();
  });

  it('a club owner lists only their own club', async () => {
    await start(OWNER);
    await waitFor(() => expect(mockRepo.listPage).toHaveBeenCalled());
    expect(mockRepo.listPage).toHaveBeenCalledWith('article', expect.objectContaining({ clubId: 'club-a' }));
  });

  it('shows an empty state and a load error', async () => {
    const ui = await start();
    expect(await ui.findByText('Nothing here yet.')).toBeTruthy();
    mockRepo.listPage.mockRejectedValue(new Error('boom'));
    await fireEvent.press(ui.getByTestId('filter-draft'));
    expect(await ui.findByText('boom')).toBeTruthy();
  });
});
