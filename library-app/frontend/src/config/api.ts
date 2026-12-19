/** Central API configuration for the local/deployed FastAPI backend. */
import { APP_CONFIG } from './env';

const rawUrl =
  process.env.EXPO_PUBLIC_API_URL ||
  process.env.EXPO_PUBLIC_BACKEND_URL ||
  APP_CONFIG.BACKEND_URL ||
  'http://127.0.0.1:8000';

export const API_URL = rawUrl.replace(/\/+$/, '');
export const API_V1_URL = `${API_URL}/v1`;
