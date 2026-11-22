// Dark-only palette: the Stitch "Ghost" colors (Arc cyan, Traveler gold, Void purple) on
// a slightly warmer, indigo-tinted night sky so it reads cozy rather than terminal. The
// original key names (text, backgroundElement, accent, ...) are kept so every screen
// picks the new look up without changes.

import '@/global.css';

import { Platform } from 'react-native';

export const Colors = {
  background: '#10121D',
  backgroundElement: '#191C2B',
  backgroundSelected: '#262A3E',
  border: 'rgba(236, 234, 244, 0.07)',

  text: '#ECEAF4',
  textSecondary: '#A2A6BF',
  // 4.8:1 on a card - it carries real content (dates, expansion names)
  textMuted: '#8387A6',

  // Player XP, completed rungs, primary buttons
  accent: '#FABC4D',
  onAccent: '#2B1D00',
  // Sync, links, secondary buttons - and the companion's own controls on Home
  arc: '#82DBFF',
  onArc: '#062433',
  // Companion Bond (hearts) - its own color so it never reads as player XP
  bond: '#FF8FB1',
  // Companion wishes (and dungeon / exotic flavor) - wishing-on-a-star purple
  void: '#D59DFF',
  onVoid: '#2A1240',
  danger: '#FF8A7A',
} as const;

export type ThemeColor = keyof typeof Colors;

// Registered names from @expo-google-fonts (loaded in app/_layout.tsx). Each weight is
// its own family, so pick the weight here instead of setting fontWeight - iOS can fall
// back to the system font when the two disagree.
export const Fonts = {
  heading: 'Geist_700Bold',
  headingSemi: 'Geist_600SemiBold',
  body: 'HankenGrotesk_400Regular',
  bodyMedium: 'HankenGrotesk_500Medium',
  // Flavor quotes. Use this family instead of fontStyle: 'italic', which iOS can't
  // synthesize for a custom font.
  bodyItalic: 'HankenGrotesk_500Medium_Italic',
  bodyBold: 'HankenGrotesk_700Bold',
  // Pixel numbers to match the sprites. Jersey 10 over Pixelify Sans: Pixelify draws 5 as
  // an S (LV 15 read "LV 1S"). Jersey runs ~0.84x the visual size of Pixelify at the same
  // fontSize, so pixel sizes are scaled up ~1.2x.
  pixel: 'Jersey10_400Regular',
  mono: Platform.select({ ios: 'ui-monospace', web: 'var(--font-mono)', default: 'monospace' }),
} as const;

export const Spacing = {
  half: 2,
  one: 4,
  two: 8,
  three: 16,
  four: 24,
  five: 32,
  six: 64,
} as const;

export const Radius = {
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  pill: 999,
} as const;

export const BottomTabInset = Platform.select({ ios: 50, android: 80 }) ?? 0;
export const MaxContentWidth = 800;
