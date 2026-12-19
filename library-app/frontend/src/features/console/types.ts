export type FeatureStatus = 'built' | 'partial' | 'not built' | 'parked';
export type ConsoleHost = 'student' | 'admin';
export type ConsoleTarget =
  | 'explore'
  | 'explore:search'
  | 'explore:title'
  | 'explore:dashboard'
  | 'notices'
  | 'collections'
  | 'admin:cms'
  | 'admin:shelf-tools'
  | 'admin:labels'
  | `explore:${string}`;

/** One row of the test console feature list. Each phase flips its own rows in registry/<lane>.ts. */
export interface FeatureRow {
  id: string;
  name: string;
  phase: string;
  status: FeatureStatus;
  /** One line: what to try. */
  howToTry: string;
  host?: ConsoleHost;
  target?: ConsoleTarget;
}
