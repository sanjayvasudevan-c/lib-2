jest.mock('../../config/env', () => ({
  APP_CONFIG: { ALLOW_DEV_QUICK_LOGIN: false, DATA_PROVIDER: 'api', COLLEGE_DOMAIN: 'college.edu' }
}));
const mockFetch = jest.fn();
jest.mock('../apiClient', () => ({
  ...jest.requireActual('../apiClient'),
  apiFetch: (...a: unknown[]) => mockFetch(...a)
}));

import { ApiError } from '../apiClient';
import { AccountTokens, AuthService } from '../authService';
import { clearTokens, getAccessToken } from '../tokenStore';

const user = (over: Record<string, unknown> = {}) => ({ uid: 'abcd1234', email: 'someone@college.edu', role: 'student', name: 'S', ...over });
const session = (u: Record<string, unknown>) => ({ accessToken: 'A', refreshToken: 'R', user: u });
const body = (i = 0) => JSON.parse(mockFetch.mock.calls[i][1].body);

describe('auth (dev quick-login OFF)', () => {
  beforeEach(async () => {
    mockFetch.mockReset();
    await clearTokens();
  });

  it('has no switchRoleForDev', () => {
    expect(AuthService.switchRoleForDev).toBeUndefined();
  });

  it('wrong password: one login call, no account is provisioned', async () => {
    mockFetch.mockRejectedValue(new ApiError(401, 'invalid_credentials'));
    await expect(AuthService.signInWithEmail('raghu@college.edu', 'student123')).rejects.toThrow(/invalid email or password/i);
    expect(mockFetch.mock.calls.map((c) => c[0])).toEqual(['/v1/auth/login']);
  });

  it('the role is the one the server returns, and the tokens are stored', async () => {
    mockFetch.mockResolvedValue(session(user({ role: 'admin' })));
    const p = await AuthService.signInWithEmail('Someone@College.edu', 'secret123');
    expect(p.role).toBe('admin');
    expect(body().email).toBe('someone@college.edu');
    expect(await getAccessToken()).toBe('A');
  });

  it('sign-in with an unverified email throws VerificationRequiredError and stores nothing', async () => {
    mockFetch.mockRejectedValue(new ApiError(403, 'email_not_verified'));
    await expect(AuthService.signInWithEmail('someone@college.edu', 'secret123')).rejects.toMatchObject({ name: 'VerificationRequiredError' });
    expect(await getAccessToken()).toBeNull();
  });

  it('registration: off-domain email is rejected before any request', async () => {
    await expect(AuthService.registerWithEmail({ email: 'x@gmail.com', password: 'secret123', name: 'X', department: 'CS' }))
      .rejects.toThrow(/college email/i);
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it('registration never sends a role, and waits for verification', async () => {
    mockFetch.mockResolvedValue({});
    await expect(AuthService.registerWithEmail({ email: 'x@college.edu', password: 'secret123', name: 'X', department: 'CS', role: 'admin' } as any))
      .rejects.toMatchObject({ name: 'VerificationRequiredError' });
    expect(body()).toEqual({ email: 'x@college.edu', password: 'secret123', name: 'X', department: 'CS' });
  });

  it('verify and reset tokens are posted without a session; a bad token reads as text', async () => {
    mockFetch.mockResolvedValue({});
    await AccountTokens.verifyEmail(' tok ');
    expect(mockFetch.mock.calls[0]).toEqual(['/v1/auth/verify-email', { method: 'POST', auth: false, body: JSON.stringify({ token: 'tok' }) }]);
    await expect(AccountTokens.resetPassword('tok', 'short')).rejects.toThrow(/at least 8/);
    mockFetch.mockRejectedValue(new ApiError(400, 'invalid_or_expired_token'));
    await expect(AccountTokens.resetPassword('tok', 'longenough1')).rejects.toThrow(/expired/);
  });
});
