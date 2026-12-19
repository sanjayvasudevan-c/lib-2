/**
 * Where the FastAPI backend is. `EXPO_PUBLIC_API_URL` (an origin, no /v1) wins; without it the app assumes the API on
 * this machine, on `EXPO_PUBLIC_API_PORT` (default 8765). The Android emulator reaches the host at 10.0.2.2.
 */
import { Platform } from 'react-native';

const host = Platform.OS === 'android' ? '10.0.2.2' : '127.0.0.1';
const port = process.env.EXPO_PUBLIC_API_PORT || '8765';

export const API_URL = (process.env.EXPO_PUBLIC_API_URL || `http://${host}:${port}`).replace(/\/+$/, '');
