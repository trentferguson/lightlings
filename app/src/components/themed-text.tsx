import { StyleSheet, Text, type TextProps } from 'react-native';

import { Colors, Fonts, ThemeColor } from '@/constants/theme';
import { useTheme } from '@/hooks/use-theme';

export type ThemedTextProps = TextProps & {
  type?:
    | 'default'
    | 'title'
    | 'small'
    | 'smallBold'
    | 'subtitle'
    | 'heading'
    | 'label'
    | 'pixel'
    | 'pixelLarge'
    | 'link'
    | 'linkPrimary'
    | 'code';
  themeColor?: ThemeColor;
};

export function ThemedText({ style, type = 'default', themeColor, ...rest }: ThemedTextProps) {
  const theme = useTheme();

  return <Text style={[{ color: theme[themeColor ?? 'text'] }, styles[type], style]} {...rest} />;
}

const styles = StyleSheet.create({
  small: {
    fontFamily: Fonts.bodyMedium,
    fontSize: 14,
    lineHeight: 20,
  },
  smallBold: {
    fontFamily: Fonts.bodyBold,
    fontSize: 14,
    lineHeight: 20,
  },
  default: {
    fontFamily: Fonts.bodyMedium,
    fontSize: 16,
    lineHeight: 24,
  },
  title: {
    fontFamily: Fonts.heading,
    fontSize: 36,
    lineHeight: 42,
    letterSpacing: -0.8,
  },
  subtitle: {
    fontFamily: Fonts.heading,
    fontSize: 26,
    lineHeight: 32,
    letterSpacing: -0.4,
  },
  heading: {
    fontFamily: Fonts.headingSemi,
    fontSize: 17,
    lineHeight: 22,
  },
  // Tiny uppercase tags (FLAWLESS, SOLO) - the only place the tracked HUD style survives
  label: {
    fontFamily: Fonts.headingSemi,
    fontSize: 10,
    lineHeight: 13,
    letterSpacing: 1.2,
    textTransform: 'uppercase',
  },
  pixel: {
    fontFamily: Fonts.pixel,
    fontSize: 19,
    lineHeight: 22,
  },
  pixelLarge: {
    fontFamily: Fonts.pixel,
    fontSize: 36,
    lineHeight: 40,
  },
  link: {
    fontFamily: Fonts.bodyMedium,
    lineHeight: 30,
    fontSize: 14,
  },
  linkPrimary: {
    fontFamily: Fonts.bodyBold,
    lineHeight: 30,
    fontSize: 14,
    color: Colors.arc,
  },
  code: {
    fontFamily: Fonts.mono,
    fontSize: 12,
  },
});
