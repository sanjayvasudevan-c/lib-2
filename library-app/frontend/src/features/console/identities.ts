import { APP_CONFIG } from '../../config/env';

export interface ConsoleIdentity {
  key: string;
  label: string;
  email: string;
  password: string;
}

const PASSWORD = 'DemoPass123!';
const domain = APP_CONFIG.COLLEGE_DOMAIN || 'cit.edu.in';
const mk = (key: string, label: string, local: string): ConsoleIdentity => ({ key, label, email: `${local}@${domain}`, password: PASSWORD });

/** The accounts `backend/scripts/seed_local.py` creates. */
export const CONSOLE_IDENTITIES: ConsoleIdentity[] = [
  mk('student', 'Student (Priya)', 'student'),
  mk('student2', 'Second student (Ravi)', 'student2'),
  mk('admin', 'Admin (librarian)', 'admin'),
  mk('editor', 'Editor', 'editor'),
  mk('club_owner', 'Club owner (Tech Circle)', 'clubowner')
];
