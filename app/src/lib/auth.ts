// Hosted sign-in with Bungie (server side: lightlings/core/signin.py). The app keeps
// a secret verifier and sends only its SHA-256; the server deep-links a one-minute
// login code back, and only code + verifier together buy a session. So a code
// caught on the way back is useless to anyone else.
import * as Crypto from 'expo-crypto';
import * as WebBrowser from 'expo-web-browser';

import { api, apiUrl, ApiError, request } from '@/lib/api';
import { clearSession, loadSession, saveSession, sessionToken } from '@/lib/session';

// Must match the server's LL_APP_SCHEME. If Expo Go ever won't hand a lightlings://
// redirect back, set both to `exp`: iOS's auth session only matches the scheme.
const SCHEME = process.env.EXPO_PUBLIC_AUTH_SCHEME ?? 'lightlings';

export class SignInError extends Error {
  // The server's codes (expired, denied, bungie, no_destiny, mismatch, bad_request)
  // plus cancelled (sheet closed) and network
  constructor(readonly code: string) {
    super(code);
  }
}

export function initAuth() {
  return loadSession(async () => (await api.health()).mode);
}

function toHex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

function base64Url(base64: string): string {
  return base64.replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function queryParams(url: string): Record<string, string> {
  const query = url.split('?')[1]?.split('#')[0] ?? '';
  const params: Record<string, string> = {};
  for (const pair of query.split('&')) {
    if (!pair) continue;
    const [key, value = ''] = pair.split('=');
    params[decodeURIComponent(key)] = decodeURIComponent(value.replace(/\+/g, ' '));
  }
  return params;
}

export async function signInWithBungie(): Promise<void> {
  const base = apiUrl();
  if (!base) throw new SignInError('network');

  // 64 hex chars: inside the server's 43-128 URL-safe verifier rule
  const verifier = toHex(await Crypto.getRandomBytesAsync(32));
  const challenge = base64Url(
    await Crypto.digestStringAsync(Crypto.CryptoDigestAlgorithm.SHA256, verifier, {
      encoding: Crypto.CryptoEncoding.BASE64,
    }),
  );

  const result = await WebBrowser.openAuthSessionAsync(
    `${base}/auth/start?challenge=${challenge}`,
    `${SCHEME}://auth`,
  );
  if (result.type !== 'success') throw new SignInError('cancelled');

  const params = queryParams(result.url);
  if (params.error || !params.code) throw new SignInError(params.error ?? 'bungie');

  try {
    const { token } = await request<{ token: string }>('/auth/exchange', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: params.code, verifier }),
    });
    await saveSession(token);
  } catch (err) {
    throw new SignInError(err instanceof ApiError ? (err.code ?? 'network') : 'network');
  }
}

// App Review's way in: the server's LL_REVIEW_CODE opens a shared demo account
// (core/signin.py review_signin). A 404 means the server has it turned off.
export async function signInWithReviewCode(code: string): Promise<void> {
  try {
    const { token } = await request<{ token: string }>('/auth/review', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code }),
    });
    await saveSession(token);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) throw new SignInError('review_off');
    throw new SignInError(err instanceof ApiError ? (err.code ?? 'network') : 'network');
  }
}

// Signs out everywhere at once; the server deletes the data in the background
export async function deleteAccount(): Promise<void> {
  await request('/auth/account', { method: 'DELETE' });
  await clearSession();
}

export async function signOut(): Promise<void> {
  if (sessionToken()) {
    // Best effort: the session ends on this phone either way
    await request('/auth/signout', { method: 'POST' }).catch(() => {});
  }
  await clearSession();
}

// Every phone signed in to this account, this one included. Unlike signOut this must
// reach the server, so a failure is thrown instead of signing out only here.
export async function signOutEverywhere(): Promise<void> {
  await request('/auth/signout-all', { method: 'POST' });
  await clearSession();
}
