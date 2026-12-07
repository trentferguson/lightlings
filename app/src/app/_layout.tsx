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
import { StyleSheet } from 'react-native';
import { GestureHandlerRootView } from 'react-native-gesture-handler';

import { AnimatedSplashOverlay } from '@/components/animated-icon';
import { CantReach, UpdateRequired } from '@/components/app-gates';
import { CelebrationHost } from '@/components/celebration-host';
import { Colors, Fonts } from '@/constants/theme';
import { api } from '@/lib/api';
import { useUpdateRequired } from '@/lib/app-version';
import { initAuth } from '@/lib/auth';
import { checkOnboarding, resetOnboarding, useOnboardingStatus } from '@/lib/onboarding';
import { signedInSinceLaunch, useAuthStatus } from '@/lib/session';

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
  const onboarding = useOnboardingStatus();
  const update = useUpdateRequired();
  useEffect(() => {
    if (!inside) {
      resetOnboarding();
      return;
    }
    checkOnboarding();
    const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone;
    // Best effort: without it, time-of-day traits use the server's zone
    if (timezone) api.setTimezone(timezone).catch(() => {});
  }, [inside]);

  // The splash stays up until AnimatedSplashOverlay mounts and hides it, so
  // rendering nothing here holds the splash while fonts load. On a font error,
  // carry on with system fonts rather than hang.
  if (!fontsLoaded && !fontError) return null;
  // Same for the stored session and the first-launch check: no flash of Home before
  // the sign-in screen or onboarding
  if (auth === 'loading') return null;
  const checking = inside && onboarding === 'unknown';
  // Only while the splash is still up. Just after signing in, the sign-in screen stays
  // until the answer comes instead (blanking here would remount the whole navigator).
  if (checking && signedInSinceLaunch()) return null;
  const home = inside && onboarding === 'done';
  // Only at launch: once you're in, a dropped connection is a message on the screen you're
  // on, not this. Signed out, it's the health probe that failed; signed in, the first check.
  const unreachable = auth === 'unreachable' || (inside && onboarding === 'unreachable');
  const gate = update ? (
    <UpdateRequired url={update.url} />
  ) : unreachable ? (
    <CantReach onRetry={auth === 'unreachable' ? initAuth : checkOnboarding} />
  ) : null;

  return (
    <GestureHandlerRootView style={styles.root}>
      <ThemeProvider value={navTheme}>
        <StatusBar style="light" />
        {/* Stays put when a gate swaps in, so the splash doesn't play again */}
        <AnimatedSplashOverlay />
        {gate ?? (
          <Stack screenOptions={{ headerShown: false }}>
            <Stack.Protected guard={!inside || checking}>
              <Stack.Screen name="sign-in" />
            </Stack.Protected>
            <Stack.Protected guard={inside && onboarding === 'needed'}>
              <Stack.Screen name="onboarding" />
            </Stack.Protected>
            <Stack.Protected guard={home}>
              <Stack.Screen name="(tabs)" />
              {/* Picking a fireteam for an expedition. Standard 'modal' (iOS page sheet) rather than
                'formSheet': a ScrollView rendered blank inside a detent form sheet in Expo Go. */}
              <Stack.Screen name="expedition" options={{ presentation: 'modal' }} />
              {/* The active companion's dressing room - a full page with a cyan "< Home" back
                button floating over it: the page scrolls under the transparent header, so the
                bar beside the button isn't dead space (iOS 26 fades content under it) */}
              <Stack.Screen
                name="customize"
                options={{
                  headerShown: true,
                  title: '',
                  headerBackTitle: 'Home',
                  headerTransparent: true,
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
                  headerTransparent: true,
                  headerShadowVisible: false,
                  headerTintColor: Colors.arc,
                  headerBackTitleStyle: { fontFamily: Fonts.bodyMedium },
                }}
              />
              {/* Its own stack (account, notifications...), each page drawing its own header so
                the companion's speech bubble can share the back link's row */}
              <Stack.Screen name="settings" />
            </Stack.Protected>
          </Stack>
        )}
        {/* Not during onboarding: the first sync's level and seals would pop up over it */}
        {home && !gate && <CelebrationHost />}
      </ThemeProvider>
    </GestureHandlerRootView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1 },
});
