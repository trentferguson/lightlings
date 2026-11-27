// The hosted sign-in session: the token api.ts sends, kept in the iOS keychain.
// A tiny store so the root layout re-renders when you sign in or out.
import * as SecureStore from 'expo-secure-store';
import { useSyncExternalStore } from 'react';
import { Platform } from 'react-native';

import { clearApiCache } from '@/lib/api-cache';

// loading: not known yet. not-needed: a self-hosted server (no sign-in).
// unreachable: no token and the server didn't answer, so we can't tell which.
export type AuthStatus = 'loading' | 'signed-in' | 'signed-out' | 'not-needed' | 'unreachable';

const KEY = 'lightlings.session';

let status: AuthStatus = 'loading';
let token: string | null = null;
// Inside since the app opened, without ever being signed out - so the splash is still up
// for anything the layout waits on (see app/_layout.tsx)
let insideSinceLaunch = true;
const listeners = new Set<() => void>();

function setStatus(next: AuthStatus) {
  status = next;
  if (next === 'signed-out' || next === 'unreachable') insideSinceLaunch = false;
  listeners.forEach((listener) => listener());
}

export function signedInSinceLaunch(): boolean {
  return insideSinceLaunch;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useAuthStatus(): AuthStatus {
  return useSyncExternalStore(subscribe, () => status);
}

export function sessionToken(): string | null {
  return token;
}

// SecureStore has no web support; the Expo web preview falls back to localStorage
const storage = {
  get: async (): Promise<string | null> => {
    if (Platform.OS !== 'web') return SecureStore.getItemAsync(KEY);
    try {
      return localStorage.getItem(KEY);
    } catch {
      return null;
    }
  },
  set: async (value: string) => {
    if (Platform.OS !== 'web') return SecureStore.setItemAsync(KEY, value);
    try {
      localStorage.setItem(KEY, value);
    } catch {}
  },
  remove: async () => {
    if (Platform.OS !== 'web') return SecureStore.deleteItemAsync(KEY);
    try {
      localStorage.removeItem(KEY);
    } catch {}
  },
};

export async function loadSession(probeMode: () => Promise<'hosted' | 'selfhost'>) {
  token = await storage.get().catch(() => null);
  if (token) {
    setStatus('signed-in');
    return;
  }
  try {
    setStatus((await probeMode()) === 'hosted' ? 'signed-out' : 'not-needed');
  } catch {
    setStatus('unreachable');
  }
}

export async function saveSession(value: string) {
  await storage.set(value);
  clearApiCache();
  token = value;
  setStatus('signed-in');
}

export async function clearSession() {
  await storage.remove().catch(() => {});
  clearApiCache();
  token = null;
  setStatus('signed-out');
}
