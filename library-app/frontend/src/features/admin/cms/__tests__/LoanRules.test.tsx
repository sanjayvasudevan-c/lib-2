import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, renderAt } from './__fixtures__/testkit';

const mockRepo = { loadConfig: jest.fn(), loadLoanRules: jest.fn() };
const mockApi = { saveSettings: jest.fn(), saveLoanRules: jest.fn() };
jest.mock('../../../../services/cms/cmsRepository', () => ({
  cmsRepository: { loadConfig: (...a: unknown[]) => mockRepo.loadConfig(...a), loadLoanRules: (...a: unknown[]) => mockRepo.loadLoanRules(...a) }
}));
jest.mock('../../../../services/cms/cmsApi', () => ({
  cmsApi: { saveSettings: (...a: unknown[]) => mockApi.saveSettings(...a), saveLoanRules: (...a: unknown[]) => mockApi.saveLoanRules(...a) }
}));

const RULES = { loanDays: 14, renewalDays: 14, maxRenewals: 1, reminderLeadDays: 1, overdueRepeatDays: 3, overdueMaxNotices: 5 };

beforeEach(() => {
  jest.clearAllMocks();
  mockRepo.loadConfig.mockResolvedValue({ quietHours: { start: '22:00', end: '07:00' } });
  mockRepo.loadLoanRules.mockResolvedValue(RULES);
});
afterEach(() => cleanup());

describe('Loan rules section of Settings', () => {
  it('shows the stored rules and saves an edit', async () => {
    mockApi.saveLoanRules.mockResolvedValue({ rules: { ...RULES, maxRenewals: 2 } });
    const ui = await renderAt({ name: 'settings' }, ADMIN);
    await ui.findByText('Loan rules');
    const field = await ui.findByTestId('field-maxRenewals');
    await fireEvent.changeText(field, '2');
    await fireEvent.press(ui.getByTestId('loanrules-save'));
    await waitFor(() => expect(mockApi.saveLoanRules).toHaveBeenCalledWith({ ...RULES, maxRenewals: 2 }));
    expect(await ui.findByTestId('loanrules-message')).toBeTruthy();
  });

  it('does not call the server for an out-of-range value', async () => {
    const ui = await renderAt({ name: 'settings' }, ADMIN);
    await fireEvent.changeText(await ui.findByTestId('field-loanDays'), '0');
    await fireEvent.press(ui.getByTestId('loanrules-save'));
    expect(mockApi.saveLoanRules).not.toHaveBeenCalled();
    expect(await ui.findByTestId('error-loanDays')).toBeTruthy();
  });

  it('starts from the defaults when config/rules was never saved', async () => {
    mockRepo.loadLoanRules.mockResolvedValue(null);
    mockApi.saveLoanRules.mockResolvedValue({ rules: RULES });
    const ui = await renderAt({ name: 'settings' }, ADMIN);
    await ui.findByText('Loan rules');
    await fireEvent.press(await ui.findByTestId('loanrules-save'));
    await waitFor(() => expect(mockApi.saveLoanRules).toHaveBeenCalledWith(RULES));
  });
});
