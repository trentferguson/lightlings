// Settings that belong to this phone rather than the account (Settings > Companions).
// Kept in SecureStore since it's already a dependency; read once when the app opens.
import * as SecureStore from 'expo-secure-store';
import { useSyncExternalStore } from 'react';
import { Platform } from 'react-native';

export type DeviceSettings = {
  speechBubbles: boolean;
  haptics: boolean;
  // Which celebration popups play (celebration-host.tsx); hidden ones are acked quietly
  celebrateLevel: boolean;
  celebrateBond: boolean;
  celebrateSeal: boolean;
  // Swaps the pixel font for Geist everywhere (components/themed-text.tsx)
  readableFont: boolean;
};

const KEY = 'lightlings.device-settings';
const DEFAULTS: DeviceSettings = {
  speechBubbles: true,
  haptics: true,
  celebrateLevel: true,
  celebrateBond: true,
  celebrateSeal: true,
  readableFont: false,
};

let settings: DeviceSettings = DEFAULTS;
const listeners = new Set<() => void>();

// SecureStore has no web support; the Expo web preview falls back to localStorage
async function read(): Promise<string | null> {
  if (Platform.OS !== 'web') return SecureStore.getItemAsync(KEY);
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

async function write(value: string) {
  if (Platform.OS !== 'web') return SecureStore.setItemAsync(KEY, value);
  try {
    localStorage.setItem(KEY, value);
  } catch {}
}

read()
  .then((stored) => {
    if (!stored) return;
    settings = { ...DEFAULTS, ...JSON.parse(stored) };
    listeners.forEach((listener) => listener());
  })
  .catch(() => {});

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function deviceSetting<K extends keyof DeviceSettings>(key: K): DeviceSettings[K] {
  return settings[key];
}

export function useDeviceSetting<K extends keyof DeviceSettings>(key: K): DeviceSettings[K] {
  return useSyncExternalStore(subscribe, () => settings[key]);
}

export function setDeviceSetting<K extends keyof DeviceSettings>(key: K, value: DeviceSettings[K]) {
  settings = { ...settings, [key]: value };
  listeners.forEach((listener) => listener());
  write(JSON.stringify(settings)).catch(() => {});
}
