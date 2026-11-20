import { Stack } from 'expo-router';

import { Colors, Fonts } from '@/constants/theme';

export default function TriumphsLayout() {
  return (
    <Stack
      screenOptions={{
        // Blend the header into the page; the back button picks up the link cyan
        headerStyle: { backgroundColor: Colors.background },
        headerShadowVisible: false,
        headerTintColor: Colors.arc,
        headerTitleStyle: { fontFamily: Fonts.headingSemi, color: Colors.text },
        headerBackTitleStyle: { fontFamily: Fonts.bodyMedium },
        contentStyle: { backgroundColor: Colors.background },
      }}>
      <Stack.Screen name="index" options={{ headerShown: false }} />
      <Stack.Screen name="seal/[id]" options={{ title: '', headerBackTitle: 'Triumphs' }} />
    </Stack>
  );
}
