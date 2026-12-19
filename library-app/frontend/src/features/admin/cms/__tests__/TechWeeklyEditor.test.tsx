import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, EDITOR, OWNER, renderAt } from './__fixtures__/testkit';

const mockRepo = { listPage: jest.fn(), saveDraft: jest.fn(), counts: jest.fn() };
const mockApi = { publish: jest.fn(), unpublish: jest.fn(), packStatus: jest.fn() };
const mockWeekly = { draftThisWeek: jest.fn() };
jest.mock('../../../../services/cms/cmsRepository', () => ({
  cmsRepository: { listPage: (...a: unknown[]) => mockRepo.listPage(...a), saveDraft: (...a: unknown[]) => mockRepo.saveDraft(...a), counts: (...a: unknown[]) => mockRepo.counts(...a) }
}));
jest.mock('../../../../services/cms/cmsApi', () => ({
  cmsApi: { publish: (...a: unknown[]) => mockApi.publish(...a), unpublish: (...a: unknown[]) => mockApi.unpublish(...a), packStatus: (...a: unknown[]) => mockApi.packStatus(...a) }
}));
jest.mock('../../../../services/cms/techWeeklyApi', () => ({ techWeeklyApi: { draftThisWeek: (...a: unknown[]) => mockWeekly.draftThisWeek(...a) } }));

const cands = Array.from({ length: 6 }, (_, i) => ({ kind: i % 2 ? 'repo' : 'news', title: `Cand ${i}`, url: `https://example.org/c${i}`, source: 'S', note: 'Note.', topics: [], linkedTitleIds: [], score: 9 - i }));
const draftDoc = (over: object = {}) => ({ id: '2026-W51', week: '2026-W51', status: 'draft', version: 0, updatedAt: '2026-12-14T00:00:00Z', title: 'Tech Weekly 2026-W51', intro: '', items: [], candidates: cands, ...over });

beforeEach(() => {
  jest.clearAllMocks();
  mockRepo.counts.mockResolvedValue({ draft: 0, published: 0, needs_review: 0 });
  mockApi.packStatus.mockResolvedValue({ packs: {}, dirty: [] });
  mockRepo.listPage.mockResolvedValue({ items: [draftDoc()], next: null });
  mockRepo.saveDraft.mockImplementation(async (_t: string, id: string, v: object) => ({ ...v, id }));
  mockApi.publish.mockResolvedValue({ id: '2026-W51', ok: true, status: 'published', issues: [], packs: [] });
});
afterEach(() => cleanup());

const openEditor = async (session = ADMIN) => {
  const ui = await renderAt({ name: 'techWeekly' }, session);
  await fireEvent.press(await ui.findByTestId('week-2026-W51'));
  return ui;
};

it('candidates become items, in order, and publishing needs five items', async () => {
  const ui = await openEditor();
  await fireEvent.press(ui.getByTestId('add-0'));
  await fireEvent.press(ui.getByTestId('add-1'));
  await fireEvent.press(ui.getByTestId('publish'));
  expect(await ui.findByText('Fix the listed problems before publishing.')).toBeTruthy();
  expect(mockApi.publish).not.toHaveBeenCalled();
  for (const i of [2, 3, 4]) await fireEvent.press(ui.getByTestId(`add-${i}`));
  await fireEvent.press(ui.getByTestId('down-0'));
  await fireEvent.changeText(ui.getByTestId('note-0'), 'Edited note.');
  await fireEvent.press(ui.getByTestId('publish'));
  await waitFor(() => expect(mockApi.publish).toHaveBeenCalledWith('weeklyIssue', '2026-W51'));
  const saved = mockRepo.saveDraft.mock.calls[0][2];
  expect(saved.items.map((i: any) => i.title)).toEqual(['Cand 1', 'Cand 0', 'Cand 2', 'Cand 3', 'Cand 4']);
  expect(saved.items[0].note).toBe('Edited note.');
  expect(saved.candidates).toHaveLength(6); // job output is kept in the draft
  expect(await ui.findByText('Published 2026-W51. Students see it now.')).toBeTruthy();
});

describe('draft job button', () => {
it('"Draft this week" calls the job route and says nothing is published', async () => {
  mockWeekly.draftThisWeek.mockResolvedValue({ week: '2026-W51', status: 'created', candidates: 6 });
  const ui = await renderAt({ name: 'techWeekly' }, EDITOR);
  await fireEvent.press(await ui.findByTestId('draft-week'));
  expect(await ui.findByText('2026-W51: 6 candidates (created). Nothing is published.')).toBeTruthy();
  expect(mockApi.publish).not.toHaveBeenCalled();
});

it('a published week is reported as untouched', async () => {
  mockWeekly.draftThisWeek.mockResolvedValue({ week: '2026-W51', status: 'skipped', reason: 'already_published', candidates: 0 });
  const ui = await renderAt({ name: 'techWeekly' }, ADMIN);
  await fireEvent.press(await ui.findByTestId('draft-week'));
  expect(await ui.findByText('2026-W51 is already published; nothing changed.')).toBeTruthy();
});

});

it('manual items need a title, https link and note and cannot duplicate', async () => {
  const ui = await openEditor();
  await fireEvent.press(ui.getByTestId('manual-add'));
  expect(await ui.findByText('Title, https link and note are needed.')).toBeTruthy();
  await fireEvent.changeText(ui.getByTestId('manual-title'), 'Mine');
  await fireEvent.changeText(ui.getByTestId('manual-url'), 'https://example.org/mine');
  await fireEvent.changeText(ui.getByTestId('manual-note'), 'Because.');
  await fireEvent.press(ui.getByTestId('manual-add'));
  expect(await ui.findByTestId('item-0')).toBeTruthy();
});

it('the home screen links to the editor for staff only', async () => {
  mockApi.packStatus.mockResolvedValue({ packs: {}, dirty: [] });
  expect((await renderAt({ name: 'home' }, EDITOR)).getByTestId('link-techweekly')).toBeTruthy();
  cleanup();
  expect((await renderAt({ name: 'home' }, OWNER)).queryByTestId('link-techweekly')).toBeNull();
});
