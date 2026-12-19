import { APP_CONFIG } from '../config/env';
import { IAuthRepository, RegisterInput, UserProfile, UserRole } from '../types';
import { SEEDED_ACCOUNTS, StoredAccount } from './devAccounts';
import { ApiError, apiFetch, onSessionExpired } from './apiClient';
import { emailInDomain, VerificationRequiredError } from './authPolicy';
import { clearTokens, getAccessToken, getRefreshToken, setTokens } from './tokenStore';

type AuthListener = (user: UserProfile | null) => void;

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function mapApiAuthError(err: unknown): string {
  if (err instanceof VerificationRequiredError) return err.message;
  if (err instanceof ApiError) {
    if (err.code === 'invalid_credentials') return 'Invalid email or password.';
    if (err.code === 'email_already_registered') return 'An account with this email already exists.';
    if (err.code === 'domain_not_allowed') return `Please use your @${APP_CONFIG.COLLEGE_DOMAIN} college email.`;
    if (err.code === 'email_not_verified') return 'Please verify your email address before signing in.';
    if (err.code === 'rate_limited') return 'Too many attempts. Please wait a minute and try again.';
    if (err.code === 'network') return 'Network error while reaching the API server. Check that the backend is running.';
    return err.message || 'Authentication failed.';
  }
  return (err as Error)?.message || 'Authentication failed.';
}

/**
 * Local Mock Authentication Manager (when APP_CONFIG.DATA_PROVIDER === 'mock').
 */
class LocalAuthManager implements IAuthRepository {
  private accounts: StoredAccount[] = [...SEEDED_ACCOUNTS];
  private currentUser: UserProfile | null = null;
  private listeners: Set<AuthListener> = new Set();
  private nextStudentNum = 9923;

  getCurrentUser(): UserProfile | null {
    return this.currentUser;
  }

  subscribe(listener: AuthListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private notifyListeners() {
    this.listeners.forEach((listener) => {
      try {
        listener(this.currentUser);
      } catch (err) {
        console.warn('Error in auth listener', err);
      }
    });
  }

  async signInWithEmail(email: string, password: string): Promise<UserProfile> {
    const cleanEmail = email.trim().toLowerCase();
    if (!EMAIL_REGEX.test(cleanEmail)) throw new Error('Please enter a valid email address.');
    if (!password || password.length < 6) throw new Error('Password must be at least 6 characters.');

    const found = this.accounts.find((acc) => acc.profile.email.toLowerCase() === cleanEmail);
    if (!found || found.password !== password) throw new Error('Invalid email or password.');

    this.currentUser = { ...found.profile };
    this.notifyListeners();
    return this.currentUser;
  }

  async registerWithEmail(input: RegisterInput): Promise<UserProfile> {
    const cleanEmail = input.email.trim().toLowerCase();
    const cleanName = input.name.trim();
    const cleanDept = input.department.trim() || 'Computer Science & Eng';

    if (!cleanName) throw new Error('Please enter your full name.');
    if (!EMAIL_REGEX.test(cleanEmail)) throw new Error('Please enter a valid email address.');
    if (!input.password || input.password.length < 6) throw new Error('Password must be at least 6 characters.');

    const exists = this.accounts.some((acc) => acc.profile.email.toLowerCase() === cleanEmail);
    if (exists) throw new Error('An account with this email already exists.');

    const assignedRole: UserRole = input.role || 'student';
    const assignedId =
      input.studentId?.trim() ||
      (assignedRole === 'admin' ? `STAFF-${this.nextStudentNum++}` : `STU-${this.nextStudentNum++}`);

    const profile: UserProfile = {
      uid: `uid-${assignedRole === 'admin' ? 'adm' : 'stu'}-${Date.now()}`,
      email: cleanEmail,
      name: cleanName,
      studentId: assignedId.toUpperCase(),
      department: cleanDept,
      role: assignedRole,
      createdAt: new Date().toISOString()
    };

    this.accounts.push({ profile, password: input.password });
    this.currentUser = { ...profile };
    this.notifyListeners();
    return this.currentUser;
  }

  async signOut(): Promise<void> {
    this.currentUser = null;
    this.notifyListeners();
  }

  switchRoleForDev?: (role: UserRole) => Promise<UserProfile | null>;

  constructor() {
    if (APP_CONFIG.ALLOW_DEV_QUICK_LOGIN) {
      this.switchRoleForDev = (role) => this.switchRoleForDevImpl(role);
    }
  }

  private async switchRoleForDevImpl(role: UserRole): Promise<UserProfile | null> {
    const targetEmail = role === 'admin' ? 'librarian@college.edu' : 'raghu@college.edu';
    const found = this.accounts.find((acc) => acc.profile.email === targetEmail);
    if (!found) return null;
    this.currentUser = { ...found.profile };
    this.notifyListeners();
    return this.currentUser;
  }
}

interface ApiUserPayload {
  uid: string;
  email: string;
  role: UserRole;
  clubId?: string;
  name?: string;
  department?: string;
  emailVerified?: boolean;
}

function toProfile(u: ApiUserPayload): UserProfile {
  return {
    uid: u.uid,
    email: u.email,
    name: u.name || u.email.split('@')[0] || 'Student',
    studentId: `STU-${u.uid.slice(0, 6).toUpperCase()}`,
    department: u.department || 'General',
    role: u.role,
    ...(u.clubId ? { clubId: u.clubId } : {}),
    createdAt: new Date().toISOString()
  };
}

/**
 * First-party FastAPI + PostgreSQL Auth manager.
 * Roles come strictly from the server-signed JWT / `/v1/auth/me`.
 */
class ApiAuthManager implements IAuthRepository {
  private currentUser: UserProfile | null = null;
  private listeners: Set<AuthListener> = new Set();
  switchRoleForDev?: (role: UserRole) => Promise<UserProfile | null>;

  constructor() {
    if (APP_CONFIG.ALLOW_DEV_QUICK_LOGIN) {
      this.switchRoleForDev = (role) => this.switchRoleForDevImpl(role);
    }
    onSessionExpired(() => {
      this.currentUser = null;
      this.notifyListeners();
    });
    void this.restoreSession();
    // Web: the tokens are shared by all tabs, so follow a sign-in or sign-out made in another one.
    if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
      window.addEventListener('storage', (e: StorageEvent) => {
        if (e.key === null || e.key === 'libnav.accessToken') void this.restoreSession();
      });
    }
  }

  private async restoreSession(): Promise<void> {
    try {
      const token = await getAccessToken();
      if (!token) {
        this.currentUser = null;
        this.notifyListeners();
        return;
      }
      const me = await apiFetch<ApiUserPayload>('/v1/auth/me');
      const prev = this.currentUser;
      if (prev && prev.uid === me.uid && prev.role === me.role) return; // same person: nothing to redraw
      this.currentUser = toProfile(me);
    } catch (err) {
      // An unreachable server must not sign the user out; only a refused account does. (A refused refresh token is
      // cleared by apiFetch itself; a 401 left over after a server error there must keep the session.)
      if (err instanceof ApiError && err.status === 403) await clearTokens();
      this.currentUser = null;
    }
    this.notifyListeners();
  }

  getCurrentUser(): UserProfile | null {
    return this.currentUser;
  }

  subscribe(listener: AuthListener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private notifyListeners() {
    this.listeners.forEach((listener) => {
      try {
        listener(this.currentUser);
      } catch (err) {
        console.warn('Error in API auth listener', err);
      }
    });
  }

  async signInWithEmail(email: string, password: string): Promise<UserProfile> {
    const cleanEmail = email.trim().toLowerCase();
    if (!EMAIL_REGEX.test(cleanEmail)) throw new Error('Please enter a valid email address.');
    if (!password || password.length < 6) throw new Error('Password must be at least 6 characters.');

    try {
      const res = await apiFetch<{ accessToken: string; refreshToken: string; user: ApiUserPayload }>(
        '/v1/auth/login',
        {
          method: 'POST',
          auth: false,
          body: JSON.stringify({ email: cleanEmail, password })
        }
      );
      await setTokens(res.accessToken, res.refreshToken);
      this.currentUser = toProfile(res.user);
      this.notifyListeners();
      return this.currentUser;
    } catch (err) {
      if (err instanceof ApiError && err.code === 'email_not_verified') {
        throw new VerificationRequiredError(
          `Please verify your email address before signing in. Check the backend console for the verification token for ${cleanEmail}.`
        );
      }
      throw new Error(mapApiAuthError(err));
    }
  }

  async registerWithEmail(input: RegisterInput): Promise<UserProfile> {
    const cleanEmail = input.email.trim().toLowerCase();
    const cleanName = input.name.trim();
    const cleanDept = input.department.trim() || 'Computer Science & Eng';

    if (!cleanName) throw new Error('Please enter your full name.');
    if (!EMAIL_REGEX.test(cleanEmail)) throw new Error('Please enter a valid email address.');
    if (!emailInDomain(cleanEmail, APP_CONFIG.COLLEGE_DOMAIN)) {
      throw new Error(`Please use your @${APP_CONFIG.COLLEGE_DOMAIN} college email.`);
    }
    if (!input.password || input.password.length < 8) {
      throw new Error('Password must be at least 8 characters.');
    }

    try {
      await apiFetch('/v1/auth/register', {
        method: 'POST',
        auth: false,
        body: JSON.stringify({
          email: cleanEmail,
          password: input.password,
          name: cleanName,
          department: cleanDept
        })
      });
    } catch (err) {
      throw new Error(mapApiAuthError(err));
    }
    throw new VerificationRequiredError(
      `Account created for ${cleanEmail}. Check the backend console for the verification link/token, verify it, then sign in.`
    );
  }

  async signOut(): Promise<void> {
    try {
      const rt = await getRefreshToken();
      if (rt) {
        await apiFetch('/v1/auth/logout', {
          method: 'POST',
          auth: false,
          body: JSON.stringify({ refreshToken: rt })
        });
      }
    } catch {
      // always clear local session even if server is unreachable
    }
    await clearTokens();
    this.currentUser = null;
    this.notifyListeners();
  }

  private async switchRoleForDevImpl(role: UserRole): Promise<UserProfile | null> {
    const domain = APP_CONFIG.COLLEGE_DOMAIN || 'cit.edu.in';
    const emailMap: Record<UserRole, string> = {
      student: `student@${domain}`,
      admin: `admin@${domain}`,
      editor: `editor@${domain}`,
      club_owner: `clubowner@${domain}`
    };
    return this.signInWithEmail(emailMap[role], 'DemoPass123!');
  }
}

export const AuthService: IAuthRepository =
  APP_CONFIG.DATA_PROVIDER === 'mock'
    ? new LocalAuthManager()
    : new ApiAuthManager();

const TOKEN_ERRORS: Record<string, string> = {
  invalid_or_expired_token: 'That token is wrong or has expired. Ask for a new one.',
  rate_limited: 'Too many tries. Wait a minute and try again.',
  network: 'No connection. Try again.',
  timeout: 'The server took too long. Try again.'
};

async function tokenCall(path: string, body: Record<string, string>): Promise<void> {
  try {
    await apiFetch(path, { method: 'POST', auth: false, body: JSON.stringify(body) });
  } catch (err) {
    const code = err instanceof ApiError ? err.code : '';
    throw new Error(TOKEN_ERRORS[code] ?? 'Request failed. Please check your details.');
  }
}

/** Email verification and password reset. Locally the token is printed by the API (no mail is sent). */
export const AccountTokens = {
  verifyEmail: (token: string) => tokenCall('/v1/auth/verify-email', { token: token.trim() }),
  forgotPassword: (email: string) => tokenCall('/v1/auth/forgot-password', { email: email.trim().toLowerCase() }),
  resetPassword(token: string, newPassword: string): Promise<void> {
    if (newPassword.length < 8) return Promise.reject(new Error('Password must be at least 8 characters.'));
    return tokenCall('/v1/auth/reset-password', { token: token.trim(), newPassword });
  }
};
