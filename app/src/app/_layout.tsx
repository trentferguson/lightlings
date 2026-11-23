import { Geist_600SemiBold, Geist_700Bold } from '@expo-google-fonts/geist';
import {
  HankenGrotesk_400Regular,
  HankenGrotesk_500Medium,
  HankenGrotesk_500Medium_Italic,
  HankenGrotesk_700Bold,
} from '@expo-google-fonts/hanken-grotesk';
import { Jersey10_400Regular } from '@expo-google-fonts/jersey-10';
import { DarkTheme, Stack, ThemeProvider } from 'expo-router';
import { useFonts } from 'expo-font';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';

import { AnimatedSplashOverlay } from '@/components/animated-icon';
import { CelebrationHost } from '@/components/celebration-host';
import { Colors, Fonts } from '@/constants/theme';
import { api } from '@/lib/api';
import { initAuth } from '@/lib/auth';
import { useAuthStatus } from '@/lib/session';

SplashScreen.preventAutoHideAsync();

// Keep the tabs underneath when the app opens straight onto a modal (deep link)
export const unstable_settings = {
  anchor: '(tabs)',
};

const navTheme = {
  ...DarkTheme,
  colors: {
    ...DarkTheme.colors,
    background: Colors.background,
    card: Colors.backgroundElement,
    border: Colors.border,
    text: Colors.text,
    primary: Colors.arc,
  },
};

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts({
    Geist_600SemiBold,
    Geist_700Bold,
    HankenGrotesk_400Regular,
    HankenGrotesk_500Medium,
    HankenGrotesk_500Medium_Italic,
    HankenGrotesk_700Bold,
    Jersey10_400Regular,
  });
  const auth = useAuthStatus();
  useEffect(() => {
    initAuth();
  }, []);
  // Hosted servers need a sign-in first; self-hosted ones go straight in
  const inside = auth === 'signed-in' || auth === 'not-needed';
  useEffect(() => {
    if (!inside) return;
    const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    // Best effort: without it, time-of-day traits use the server's zone
    if (timezone) api.setTimezone(timezone).catch(() => {});
  }, [inside]);

  // The splash stays up until AnimatedSplashOverlay mounts and hides it, so
  // rendering nothing here holds the splash while fonts load. On a font error,
  // carry on with system fonts rather than hang.
  if (!fontsLoaded && !fontError) return null;
  // Same for the stored session: no flash of Home before the sign-in screen
  if (auth === 'loading') return null;

  return (
    <ThemeProvider value={navTheme}>
      <StatusBar style="light" />
      <AnimatedSplashOverlay />
      <Stack screenOptions={{ headerShown: false }}>
        <Stack.Protected guard={!inside}>
          <Stack.Screen name="sign-in" />
        </Stack.Protected>
        <Stack.Protected guard={inside}>
          <Stack.Screen name="(tabs)" />
          {/* Picking a fireteam for an expedition. Standard 'modal' (iOS page sheet) rather than
              'formSheet': a ScrollView rendered blank inside a detent form sheet in Expo Go. */}
          <Stack.Screen name="expedition" options={{ presentation: 'modal' }} />
          {/* The active companion's dressing room - a full page with a header that blends into
              the page and a cyan "< Home" back button */}
          <Stack.Screen
            name="customize"
            options={{
              headerShown: true,
              title: '',
              headerBackTitle: 'Home',
              headerStyle: { backgroundColor: Colors.background },
              headerShadowVisible: false,
              headerTintColor: Colors.arc,
              headerBackTitleStyle: { fontFamily: Fonts.bodyMedium },
            }}
          />
          <Stack.Screen
            name="trinkets"
            options={{
              headerShown: true,
              title: '',
              headerBackTitle: 'Back',
              headerStyle: { backgroundColor: Colors.background },
              headerShadowVisible: false,
              headerTintColor: Colors.arc,
              headerBackTitleStyle: { fontFamily: Fonts.bodyMedium },
            }}
          />
        </Stack.Protected>
      </Stack>
      {inside && <CelebrationHost />}
    </ThemeProvider>
  );
}
