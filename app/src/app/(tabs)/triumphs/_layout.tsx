import { Stack } from 'expo-router';

import { Colors, Fonts } from '@/constants/theme';

export default function TriumphsLayout() {
  return (
    <Stack
      screenOptions={{
        // Only the back button shows (link cyan), floating over the page as it scrolls under
        // the transparent header - like Customize
        headerTransparent: true,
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
