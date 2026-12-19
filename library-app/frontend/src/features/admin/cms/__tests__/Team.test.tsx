import { cleanup, fireEvent, waitFor } from '@testing-library/react-native';
import { ADMIN, renderAt } from './__fixtures__/testkit';

const mockApi = { setRole: jest.fn() };
jest.mock('../../../../services/cms/cmsRepository', () => ({ cmsRepository: { allIds: async () => ['club-a', 'club-b'] } }));
jest.mock('../../../../services/cms/cmsApi', () => ({ cmsApi: { setRole: (...a: unknown[]) => mockApi.setRole(...a) } }));

beforeEach(() => jest.clearAllMocks());
afterEach(() => cleanup());

describe('Team', () => {
  it('grants an editor role by email', async () => {
    mockApi.setRole.mockResolvedValue({});
    const ui = await renderAt({ name: 'team' }, ADMIN);
    await fireEvent.changeText(ui.getByTestId('team-email'), 'e@college.edu');
    await fireEvent.press(ui.getByTestId('team-submit'));
    await waitFor(() => expect(mockApi.setRole).toHaveBeenCalledWith({ email: 'e@college.edu', role: 'editor' }));
    expect(await ui.findByText(/next time they sign in/)).toBeTruthy();
  });

  it('club owner needs a club and sends clubId', async () => {
    mockApi.setRole.mockResolvedValue({});
    const ui = await renderAt({ name: 'team' }, ADMIN);
    await fireEvent.changeText(ui.getByTestId('team-email'), 'c@college.edu');
    await fireEvent.press(ui.getByTestId('role-club_owner'));
    expect(ui.getByTestId('club-required')).toBeTruthy();
    await fireEvent.press(ui.getByTestId('team-submit'));
    expect(mockApi.setRole).not.toHaveBeenCalled();
    await fireEvent.press(await ui.findByTestId('club-club-b'));
    await fireEvent.press(ui.getByTestId('team-submit'));
    await waitFor(() => expect(mockApi.setRole).toHaveBeenCalledWith({ email: 'c@college.edu', role: 'club_owner', clubId: 'club-b' }));
  });
});
