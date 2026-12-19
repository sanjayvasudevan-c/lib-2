import type { FeatureRow } from '../types';

/** Features that need a scheduled job; push and email only print to the API console locally. */
export const PARKED_ROWS: FeatureRow[] = [
  { id: 'push-reminders', name: 'Push reminders', phase: 'Parked', status: 'built',
    howToTry: 'Sign in on a device, allow notifications in Settings, run the morning job. Push needs an EAS build; locally the notice appears under Notices.' },
  { id: 'email-reminders', name: 'Email reminders', phase: 'Parked', status: 'built',
    howToTry: 'Turn on email reminders in Settings and run the morning job. Without a Brevo key the message is printed by the API.' },
  { id: 'leaderboard', name: 'Monthly leaderboard', phase: 'Parked', status: 'built',
    howToTry: 'Opt in on the Dashboard and run the nightly job. Run the nightly job first.' },
  { id: 'tech-weekly-drafts', name: 'Tech Weekly candidate drafts', phase: 'Parked', status: 'built',
    howToTry: 'Use Draft this week in the Tech Weekly editor. Uses the offline fixture source.' },
  { id: 'search-miss-insights', name: 'Search-miss insights', phase: 'Parked', status: 'built',
    howToTry: 'Search for something the catalog lacks and look at the insights list.' }
];
