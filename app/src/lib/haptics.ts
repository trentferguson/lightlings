// expo-haptics behind the Haptics setting. Import this, never expo-haptics directly.
import * as ExpoHaptics from 'expo-haptics';

import { deviceSetting } from '@/lib/device-settings';

export { ImpactFeedbackStyle, NotificationFeedbackType } from 'expo-haptics';

export function selectionAsync(): Promise<void> {
  return deviceSetting('haptics') ? ExpoHaptics.selectionAsync() : Promise.resolve();
}

export function impactAsync(style?: ExpoHaptics.ImpactFeedbackStyle): Promise<void> {
  return deviceSetting('haptics') ? ExpoHaptics.impactAsync(style) : Promise.resolve();
}

export function notificationAsync(type?: ExpoHaptics.NotificationFeedbackType): Promise<void> {
  return deviceSetting('haptics') ? ExpoHaptics.notificationAsync(type) : Promise.resolve();
}
