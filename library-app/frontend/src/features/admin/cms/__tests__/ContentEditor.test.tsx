import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, OWNER, doc, renderAt } from './__fixtures__/testkit';

const mockRepo = { getDoc: jest.fn(), saveDraft: jest.fn(), deleteDraft: jest.fn(), allIds: jest.fn() };
const mockApi = { publish: jest.fn(), unpublish: jest.fn(), validateRemote: jest.fn() };
jest.mock('../../../../services/cms/cmsRepository', () => ({
  cmsRepository: {
    getDoc: (...a: unknown[]) => mockRepo.getDoc(...a),
    saveDraft: (...a: unknown[]) => mockRepo.saveDraft(...a),
    deleteDraft: (...a: unknown[]) => mockRepo.deleteDraft(...a),
    allIds: (...a: unknown[]) => mockRepo.allIds(...a)
  }
}));
jest.mock('../../../../services/cms/cmsApi', () => ({
  cmsApi: {
    publish: (...a: unknown[]) => mockApi.publish(...a),
    unpublish: (...a: unknown[]) => mockApi.unpublish(...a),
    validateRemote: (...a: unknown[]) => mockApi.validateRemote(...a)
  }
}));
jest.mock('../../../../services/catalogRepository', () => ({ loadCatalog: jest.fn(async () => ({ titles: [{ id: 'T1' }] })) }));

const article = (over: Record<string, unknown> = {}) => ({
  ...doc('p1'), kind: 'article', clubId: 'club-a', title: 'Hello', excerpt: 'Short', body: 'Body', topics: ['linux'], ...over
});
const open = (id?: string, session = ADMIN) => renderAt({ name: 'editor', params: { type: 'article', id } }, session);

beforeEach(() => {
  jest.clearAllMocks();
  mockRepo.allIds.mockImplementation(async (c: string) => (c === 'topics' ? ['linux'] : ['club-a']));
  mockRepo.saveDraft.mockImplementation(async (_t: string, id: string | null, v: Record<string, unknown>) => ({ ...v, id: id ?? 'new1', status: 'draft', version: 0 }));
});
afterEach(() => cleanup());

describe('ContentEditorScreen', () => {
  it('loads an existing doc into the form and shows its status', async () => {
    mockRepo.getDoc.mockResolvedValue(article());
    const ui = await open('p1');
    expect((await ui.findByTestId('field-title')).props.value).toBe('Hello');
    expect(ui.getByTestId('editor-status').props.children).toBe('Status: draft');
    expect(ui.getByTestId('act-delete')).toBeTruthy();
    expect(ui.queryByTestId('act-unpublish')).toBeNull();
  });

  it('live validation shows errors while typing and a draft with problems still saves', async () => {
    const ui = await open();
    await fireEvent.changeText(await ui.findByTestId('field-title'), 'T');
    await fireEvent.changeText(ui.getByTestId('field-excerpt'), 'x'.repeat(300));
    expect(ui.getByTestId('error-excerpt')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('act-save'));
    expect(await ui.findByText('Saved as draft.')).toBeTruthy();
    expect(mockRepo.saveDraft).toHaveBeenCalledWith('article', null, expect.objectContaining({ excerpt: 'x'.repeat(300) }), { uid: 'admin1' });
  });

  it('publishing shows the server issues under the right field', async () => {
    mockRepo.getDoc.mockResolvedValue(article());
    mockApi.publish.mockRejectedValue(Object.assign(new Error('x'), { code: 'content_invalid', issues: [['body', 'too_long']] }));
    const ui = await open('p1');
    await ui.findByTestId('field-title');
    await fireEvent.press(ui.getByTestId('act-publish'));
    expect(await ui.findByTestId('error-body')).toBeTruthy();
    expect(ui.getByText('Some fields need fixing.')).toBeTruthy();
    expect(mockApi.publish).toHaveBeenCalledWith('article', 'p1');
    await fireEvent.changeText(ui.getByTestId('field-body'), 'edited');
    await waitFor(() => expect(ui.queryByTestId('error-body')).toBeNull());
  });

  it('a successful publish saves first, then publishes once, and a double tap is ignored', async () => {
    mockRepo.getDoc.mockResolvedValueOnce(article()).mockResolvedValue(article({ status: 'published' }));
    let release: (v: unknown) => void = () => undefined;
    mockApi.publish.mockImplementation(() => new Promise((r) => (release = r)));
    const ui = await open('p1');
    await ui.findByTestId('field-title');
    await fireEvent.press(ui.getByTestId('act-publish'));
    await fireEvent.press(ui.getByTestId('act-publish'));
    await waitFor(() => expect(mockApi.publish).toHaveBeenCalledTimes(1));
    release({ id: 'p1', packs: [{ name: 'hub', v: 4 }] });
    expect(await ui.findByText('Published (hub v4).')).toBeTruthy();
    expect(mockRepo.saveDraft).toHaveBeenCalledTimes(1);
    expect(await ui.findByTestId('act-unpublish')).toBeTruthy();
    expect(ui.queryByTestId('act-delete')).toBeNull(); // only drafts can be deleted
  });

  it('Validate on server reports ok or issues', async () => {
    mockRepo.getDoc.mockResolvedValue(article());
    mockApi.validateRemote.mockResolvedValueOnce({ ok: false, issues: [['topics', 'bad_ref']] }).mockResolvedValueOnce({ ok: true, issues: [] });
    const ui = await open('p1');
    await ui.findByTestId('field-title');
    await fireEvent.press(ui.getByTestId('act-validate'));
    expect(await ui.findByTestId('error-topics')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('act-validate'));
    expect(await ui.findByText('Looks good. Ready to publish.')).toBeTruthy();
    expect(ui.queryByTestId('error-topics')).toBeNull();
  });

  it('Delete draft removes it and goes back', async () => {
    mockRepo.getDoc.mockResolvedValue(article());
    mockRepo.deleteDraft.mockResolvedValue(undefined);
    const ui = await open('p1');
    await ui.findByTestId('field-title');
    await fireEvent.press(ui.getByTestId('act-delete'));
    await waitFor(() => expect(mockRepo.deleteDraft).toHaveBeenCalledWith('article', 'p1'));
  });

  it('Save as copy creates a new draft without the schedule', async () => {
    mockRepo.getDoc.mockResolvedValue(article({ publishAt: '2027-01-01T00:00:00Z' }));
    const ui = await open('p1');
    await ui.findByTestId('field-title');
    await fireEvent.press(ui.getByTestId('act-copy'));
    await waitFor(() => expect(mockRepo.saveDraft).toHaveBeenCalled());
    const [, id, value] = mockRepo.saveDraft.mock.calls[0];
    expect(id).toBeNull();
    expect(value.publishAt).toBeUndefined();
  });

  it('the Publish at field validates the date', async () => {
    const ui = await open();
    await fireEvent.changeText(await ui.findByTestId('field-publishAt'), 'next tuesday');
    expect(ui.getByTestId('error-publishAt')).toBeTruthy();
    await fireEvent.changeText(ui.getByTestId('field-publishAt'), '2027-01-15T10:00:00Z');
    expect(ui.queryByTestId('error-publishAt')).toBeNull();
  });

  it('a club owner gets their club pre-filled and locked', async () => {
    const ui = await open(undefined, OWNER);
    const field = await ui.findByTestId('field-clubId');
    expect(field.props.value).toBe('club-a');
    expect(field.props.editable).toBe(false);
    await fireEvent.changeText(ui.getByTestId('field-title'), 'Mine');
    await fireEvent.press(ui.getByTestId('act-save'));
    await waitFor(() => expect(mockRepo.saveDraft).toHaveBeenCalled());
    expect(mockRepo.saveDraft.mock.calls[0][2].clubId).toBe('club-a');
  });

  it('a natural-key type will not save without its key', async () => {
    const ui = await renderAt({ name: 'editor', params: { type: 'topic' } }, ADMIN);
    await fireEvent.changeText(await ui.findByTestId('field-name'), 'Linux');
    await fireEvent.press(ui.getByTestId('act-save'));
    expect(await ui.findByText(/Fill in/)).toBeTruthy();
    expect(mockRepo.saveDraft).not.toHaveBeenCalled();
  });
});
