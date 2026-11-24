// First launch: first sync -> import or start fresh -> how progress works -> your
// companion. Shown while the server's history mode is null (lib/onboarding.ts).
import { Stack } from 'expo-router';

import { Colors } from '@/constants/theme';

export default function OnboardingLayout() {
  return (
    <Stack
      screenOptions={{ headerShown: false, contentStyle: { backgroundColor: Colors.background } }}
    />
  );
}
