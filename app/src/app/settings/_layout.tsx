// Settings and its sub-pages. Each page draws its own header (components/settings-ui.tsx).
import { Stack } from 'expo-router';

import { Colors } from '@/constants/theme';

export default function SettingsLayout() {
  return (
    <Stack
      screenOptions={{ headerShown: false, contentStyle: { backgroundColor: Colors.background } }}
    />
  );
}
