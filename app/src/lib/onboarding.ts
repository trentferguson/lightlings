// Whether to show the first-launch flow. The server's history mode is null until the
// player picks "bring my history" or "start fresh", which the flow saves as its last
// step - so quitting halfway starts it again next time.
import { useSyncExternalStore } from 'react';

import { api, serverUnreachable } from '@/lib/api';

// unknown: not asked yet (or signed out). unreachable: the server didn't answer, so the
// root layout shows "Can't reach Lightlings" until a retry gets through.
export type OnboardingStatus = 'unknown' | 'needed' | 'done' | 'unreachable';

let status: OnboardingStatus = 'unknown';
const listeners = new Set<() => void>();

function setStatus(next: OnboardingStatus) {
  status = next;
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useOnboardingStatus(): OnboardingStatus {
  return useSyncExternalStore(subscribe, () => status);
}

export async function checkOnboarding() {
  try {
    setStatus((await api.historyMode()).mode === null ? 'needed' : 'done');
  } catch (err) {
    // Any other error: let Home show it instead of trapping you in onboarding
    setStatus(serverUnreachable(err) ? 'unreachable' : 'done');
  }
}

export function finishOnboarding() {
  setStatus('done');
}

export function resetOnboarding() {
  setStatus('unknown');
}
