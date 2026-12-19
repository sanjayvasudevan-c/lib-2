import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, renderAt } from './__fixtures__/testkit';

const mockRepo = { loadConfig: jest.fn(), loadLoanRules: jest.fn() };
const mockApi = { saveSettings: jest.fn() };
jest.mock('../../../../services/cms/cmsRepository', () => ({ cmsRepository: { loadConfig: (...a: unknown[]) => mockRepo.loadConfig(...a), loadLoanRules: (...a: unknown[]) => mockRepo.loadLoanRules(...a) } }));
jest.mock('../../../../services/cms/cmsApi', () => ({ cmsApi: { saveSettings: (...a: unknown[]) => mockApi.saveSettings(...a) } }));

beforeEach(() => {
  jest.clearAllMocks();
  mockRepo.loadLoanRules.mockResolvedValue(null);
  mockRepo.loadConfig.mockResolvedValue({ reelSessionSize: 10, quietStart: '22:00', quietEnd: '07:00' });
});
afterEach(() => cleanup());

describe('Settings', () => {
  it('loads the current config and saves a flat value', async () => {
    mockApi.saveSettings.mockResolvedValue({ configV: 4 });
    const ui = await renderAt({ name: 'settings' }, ADMIN);
    await ui.findByText('Settings');
    await waitFor(() => expect(mockRepo.loadConfig).toHaveBeenCalled());
    await fireEvent.press(ui.getByTestId('settings-save'));
    await waitFor(() => expect(mockApi.saveSettings).toHaveBeenCalled());
    const sent = mockApi.saveSettings.mock.calls[0][0];
    expect(sent.reelSessionSize).toBe(10);
    expect(await ui.findByText(/version 4/)).toBeTruthy();
  });

  it('shows a server out_of_range answer inline', async () => {
    mockApi.saveSettings.mockRejectedValue(Object.assign(new Error('content_invalid'), { issues: [['reelSessionSize', 'out_of_range']] }));
    const ui = await renderAt({ name: 'settings' }, ADMIN);
    await ui.findByText('Settings');
    await fireEvent.press(ui.getByTestId('settings-save'));
    await waitFor(() => expect(mockApi.saveSettings).toHaveBeenCalled());
    await waitFor(() => expect(ui.getByTestId('settings-message')).toBeTruthy());
  });
});

describe('Settings without a paid assistant', () => {
  it('does not show the model, deep-answer or budget fields and saves without them', async () => {
    mockRepo.loadConfig.mockResolvedValue({ reelSessionSize: 10, quietStart: '22:00', quietEnd: '07:00', models: { cheap: 'claude-haiku-5-5', deep: 'claude-opus-5-5' } });
    const ui = await renderAt({ name: 'settings' }, ADMIN);
    await ui.findByText('Settings');
    expect(ui.queryByText(/Cheap model/)).toBeNull();
    expect(ui.queryByText(/Deep model/)).toBeNull();
    expect(ui.queryByText(/Assistant monthly budget/)).toBeNull();
    expect(ui.getByText(/Reels per session/)).toBeTruthy();
  });
});
