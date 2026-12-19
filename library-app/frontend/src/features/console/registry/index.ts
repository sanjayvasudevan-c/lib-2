import type { FeatureRow } from '../types';
import { CORE_ROWS } from './core';
import { V6_ROWS } from './v6';
import { V7_ROWS } from './v7';
import { V8_ROWS } from './v8';
import { V9_ROWS } from './v9';
import { LATER_ROWS } from './later';
import { PARKED_ROWS } from './parked';

const ROWS: FeatureRow[] = [...CORE_ROWS, ...V6_ROWS, ...V7_ROWS, ...V8_ROWS, ...V9_ROWS, ...LATER_ROWS, ...PARKED_ROWS];
export const ALL_FEATURES: FeatureRow[] = ROWS;
