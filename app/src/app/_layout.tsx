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

import { AnimatedSplashOverlay } from '@/components/animated-icon';
import { CelebrationHost } from '@/components/celebration-host';
import { Colors, Fonts } from '@/constants/theme';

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

  // The splash stays up until AnimatedSplashOverlay mounts and hides it, so
  // rendering nothing here holds the splash while fonts load. On a font error,
  // carry on with system fonts rather than hang.
  if (!fontsLoaded && !fontError) return null;

  return (
    <ThemeProvider value={navTheme}>
      <StatusBar style="light" />
      <AnimatedSplashOverlay />
      <Stack screenOptions={{ headerShown: false }}>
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
      </Stack>
      <CelebrationHost />
    </ThemeProvider>
  );
}
