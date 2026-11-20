import { ActivityIndicator, Pressable, StyleSheet } from 'react-native';

import { ThemedText } from '@/components/themed-text';
import { Colors, Radius, Spacing } from '@/constants/theme';

type Props = {
  label: string;
  onPress: () => void;
  // primary: gold fill. ghost: tinted outline, for secondary actions
  variant?: 'primary' | 'ghost';
  color?: string;
  textColor?: string;
  busy?: boolean;
  disabled?: boolean;
  small?: boolean;
};

export function PillButton({
  label,
  onPress,
  variant = 'primary',
  color = variant === 'primary' ? Colors.accent : Colors.arc,
  textColor: textColorProp,
  busy = false,
  disabled = false,
  small = false,
}: Props) {
  const primary = variant === 'primary';
  // A primary button you can't press yet goes grey rather than dim gold, which still
  // looked tappable. (Busy keeps its color - the press did happen.)
  const inactive = primary && disabled && !busy;
  const textColor = inactive ? Colors.textMuted : primary ? (textColorProp ?? Colors.onAccent) : color;

  return (
    <Pressable
      onPress={onPress}
      disabled={disabled || busy}
      accessibilityRole="button"
      accessibilityLabel={label}
      style={({ pressed }) => [
        styles.button,
        small && styles.small,
        primary
          ? { backgroundColor: inactive ? Colors.backgroundSelected : color }
          : { borderColor: `${color}66`, backgroundColor: `${color}12`, borderWidth: 1 },
        (pressed || busy || (disabled && !inactive)) && styles.dimmed,
        pressed && styles.pressed,
      ]}>
      {busy ? (
        <ActivityIndicator size="small" color={textColor} />
      ) : (
        <ThemedText type="smallBold" style={{ color: textColor }}>
          {label}
        </ThemedText>
      )}
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 44,
    paddingHorizontal: Spacing.four,
    borderRadius: Radius.pill,
  },
  small: { minHeight: 34, paddingHorizontal: Spacing.three, minWidth: 72 },
  dimmed: { opacity: 0.65 },
  pressed: { transform: [{ scale: 0.97 }] },
});
