// This build's version, sent with every request, and whether the server says it's too old
// (LL_MIN_APP_VERSION). Once it does, the root layout shows "Time for an update" for the
// rest of the session.
import Constants from 'expo-constants';
import { useSyncExternalStore } from 'react';

// app.json's version: expo-application would report Expo Go's own version in Expo Go
export const APP_VERSION = Constants.expoConfig?.version ?? '0.0.0';

// undefined: fine so far. null: update needed, but the server gave no link.
let updateUrl: string | null | undefined;
const listeners = new Set<() => void>();

export function requireUpdate(url: string | null) {
  if (updateUrl !== undefined) return;
  updateUrl = url;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useUpdateRequired(): { url: string | null } | null {
  const url = useSyncExternalStore(subscribe, () => updateUrl);
  return url === undefined ? null : { url };
}
