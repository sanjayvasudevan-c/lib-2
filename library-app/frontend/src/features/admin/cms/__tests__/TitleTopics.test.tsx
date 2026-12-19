import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, renderAt } from './__fixtures__/testkit';

const mockRepo = { allIds: jest.fn(), getTitle: jest.fn(), getDoc: jest.fn() };
const mockApi = { setTitleTopics: jest.fn() };
jest.mock('../../../../services/cms/cmsRepository', () => ({
  cmsRepository: {
    allIds: (...a: unknown[]) => mockRepo.allIds(...a),
    getTitle: (...a: unknown[]) => mockRepo.getTitle(...a),
    getDoc: (...a: unknown[]) => mockRepo.getDoc(...a)
  }
}));
jest.mock('../../../../services/cms/cmsApi', () => ({ cmsApi: { setTitleTopics: (...a: unknown[]) => mockApi.setTitleTopics(...a) } }));
const TITLE = { id: 't1', title: 'Deep Learning', authors: ['A B'], callNo: '006.31' };
jest.mock('../../../../services/catalogRepository', () => ({
  loadCatalog: async () => ({ search: () => [TITLE] })
}));

beforeEach(() => {
  jest.clearAllMocks();
  mockRepo.allIds.mockResolvedValue(['machine-learning', 'databases', 'ai']);
  mockRepo.getTitle.mockResolvedValue({ topics: [{ slug: 'ai', source: 'ddc' }, { slug: 'machine-learning', source: 'summary' }] });
  mockRepo.getDoc.mockResolvedValue(null);
});
afterEach(() => cleanup());

const open = async () => {
  const ui = await renderAt({ name: 'titleTopics' }, ADMIN);
  await fireEvent.changeText(ui.getByTestId('topics-search'), 'deep');
  await fireEvent.press(await ui.findByTestId('pick-t1'));
  await ui.findByText('ai');
  return ui;
};

describe('TitleTopics', () => {
  it('shows each topic with a plain source label', async () => {
    const ui = await open();
    expect(ui.getByText('from call number')).toBeTruthy();
    expect(ui.getByText('from summary')).toBeTruthy();
    expect(ui.getByText('No summary yet')).toBeTruthy();
  });

  it('remove sends exactly {add:[], remove:[slug]} and says it stays removed', async () => {
    mockApi.setTitleTopics.mockResolvedValue({ topics: [{ slug: 'machine-learning', source: 'summary' }] });
    const ui = await open();
    await fireEvent.press(ui.getByTestId('remove-ai'));
    await waitFor(() => expect(mockApi.setTitleTopics).toHaveBeenCalledWith('t1', [], ['ai']));
    expect(await ui.findByText(/stay removed/)).toBeTruthy();
  });

  it('adds only a term from the vocabulary', async () => {
    mockApi.setTitleTopics.mockResolvedValue({ topics: [{ slug: 'ai', source: 'ddc' }, { slug: 'databases', source: 'admin' }] });
    const ui = await open();
    await fireEvent.changeText(ui.getByTestId('topics-term'), 'nonsense');
    expect(ui.getByTestId('unknown-topic')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('topics-add'));
    expect(mockApi.setTitleTopics).not.toHaveBeenCalled();
    await fireEvent.changeText(ui.getByTestId('topics-term'), 'databases');
    await fireEvent.press(ui.getByTestId('topics-add'));
    await waitFor(() => expect(mockApi.setTitleTopics).toHaveBeenCalledWith('t1', ['databases'], []));
  });
});
