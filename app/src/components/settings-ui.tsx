// The Settings pages' building blocks (src/app/settings/). One rule for what goes where:
// something people change often is a row or toggle on the main page; anything rarer, or
// new, gets a row that opens its own page.
import { router } from 'expo-router';
import { SymbolView, type SymbolViewProps } from 'expo-symbols';
import { Children, Fragment, isValidElement, type ReactNode } from 'react';
import { Pressable, ScrollView, StyleSheet, Switch, View } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';

import { Companion } from '@/components/companion';
import { NightSky } from '@/components/night-sky';
import { ThemedText } from '@/components/themed-text';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';
import type { CompanionData, CompanionVariant } from '@/lib/api';

type Symbol = SymbolViewProps['name'];

// The pages draw their own header (the companion's bubble shares the back link's row,
// which a native header bar wouldn't allow)
export function SettingsPage({
  back,
  title,
  intro,
  companion,
  children,
}: {
  back: string;
  title: string;
  intro?: string;
  companion?: { data: CompanionData; variant?: CompanionVariant; line: string | null } | null;
  children: ReactNode;
}) {
  const bottom = useSafeAreaInsets().bottom;
  return (
    <View style={styles.page}>
      {companion && <NightSky bright={false} />}
      <SafeAreaView style={styles.safeArea} edges={['top']}>
        <ScrollView
          contentContainerStyle={[styles.content, { paddingBottom: Spacing.five + bottom }]}
          showsVerticalScrollIndicator={false}>
          <View style={styles.header}>
            <Pressable
              onPress={() => router.back()}
              hitSlop={8}
              accessibilityRole="button"
              accessibilityLabel={`Back to ${back}`}
              style={({ pressed }) => [styles.back, pressed && styles.pressed]}>
              <SymbolView
                name={{ ios: 'chevron.left', android: 'chevron_left', web: 'chevron_left' }}
                size={16}
                weight="semibold"
                tintColor={Colors.arc}
              />
              <ThemedText style={styles.backText}>{back}</ThemedText>
            </Pressable>
            <ThemedText type="title" style={styles.title}>
              {title}
            </ThemedText>
            {companion && <Watching {...companion} />}
          </View>
          {intro && (
            <ThemedText themeColor="textSecondary" style={styles.intro}>
              {intro}
            </ThemedText>
          )}
          {children}
        </ScrollView>
      </SafeAreaView>
    </View>
  );
}

// Your companion beside the title, bubble on the back link's row, tail down to it
function Watching({
  data,
  variant,
  line,
}: {
  data: CompanionData;
  variant?: CompanionVariant;
  line: string | null;
}) {
  return (
    <View style={styles.watching} pointerEvents="none">
      {line && (
        <>
          <View style={styles.bubble}>
            <ThemedText style={styles.bubbleText} numberOfLines={1}>
              {line}
            </ThemedText>
          </View>
          <View style={styles.tail} />
        </>
      )}
      <View style={styles.flipped}>
        <Companion companion={data} variant={variant} scale={1} />
      </View>
    </View>
  );
}

// A labelled card of rows, divided where the rows meet
export function SettingsGroup({
  label,
  footer,
  danger = false,
  children,
}: {
  label?: string;
  footer?: string;
  danger?: boolean;
  children: ReactNode;
}) {
  const rows = Children.toArray(children).filter(isValidElement);
  return (
    <View style={styles.group}>
      {label && (
        <ThemedText type="label" themeColor="textMuted" style={styles.groupLabel}>
          {label}
        </ThemedText>
      )}
      <View style={[styles.card, danger && styles.dangerCard]}>
        {rows.map((row, i) => (
          <Fragment key={row.key ?? i}>
            {i > 0 && <View style={[styles.divider, hasIcon(row) && styles.dividerInset]} />}
            {row}
          </Fragment>
        ))}
      </View>
      {footer && (
        <ThemedText type="small" themeColor="textMuted" style={styles.groupFooter}>
          {footer}
        </ThemedText>
      )}
    </View>
  );
}

function hasIcon(row: React.ReactElement): boolean {
  return !!(row.props as { icon?: unknown }).icon;
}

type RowProps = {
  title: string;
  detail?: string | null;
  icon?: { symbol: Symbol; color: string };
  value?: string | null;
  // Opens something: shows a chevron
  onPress?: () => void;
  // Not built yet: greyed out with a "Soon" tag, nothing happens on tap
  soon?: boolean;
  // A switch instead of a value
  toggle?: { value: boolean; onChange?: (value: boolean) => void };
  // Plain text in this color, for actions like Sign out
  tone?: 'arc' | 'danger';
  // Anything else on the right (e.g. a small button)
  right?: ReactNode;
};

export function SettingsRow({
  title,
  detail,
  icon,
  value,
  onPress,
  soon = false,
  toggle,
  tone,
  right,
}: RowProps) {
  const color = tone === 'arc' ? Colors.arc : tone === 'danger' ? Colors.danger : Colors.text;
  const body = (
    <>
      {icon && <IconTile symbol={icon.symbol} color={soon ? Colors.textMuted : icon.color} />}
      <View style={styles.rowText}>
        <ThemedText
          style={[styles.rowTitle, { color: soon ? Colors.textSecondary : color }, tone && styles.action]}>
          {title}
        </ThemedText>
        {detail && <ThemedText style={styles.rowDetail}>{detail}</ThemedText>}
      </View>
      {soon && <SoonTag />}
      {value && <ThemedText style={styles.rowValue}>{value}</ThemedText>}
      {right}
      {toggle && (
        <Switch
          value={toggle.value}
          onValueChange={toggle.onChange}
          disabled={soon || !toggle.onChange}
          trackColor={{ true: Colors.arc, false: '#3A3F57' }}
          ios_backgroundColor="#3A3F57"
          thumbColor="#FFFFFF"
          accessibilityLabel={title}
        />
      )}
      {onPress && !soon && (
        <SymbolView
          name={{ ios: 'chevron.right', android: 'chevron_right', web: 'chevron_right' }}
          size={13}
          weight="semibold"
          tintColor={Colors.textMuted}
        />
      )}
    </>
  );

  if (!onPress || soon) {
    return (
      <View style={[styles.row, detail ? styles.rowTall : null]} accessible={!toggle}>
        {body}
      </View>
    );
  }
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      style={({ pressed }) => [styles.row, detail ? styles.rowTall : null, pressed && styles.rowPressed]}>
      {body}
    </Pressable>
  );
}

export function IconTile({ symbol, color }: { symbol: Symbol; color: string }) {
  return (
    <View style={[styles.tile, { backgroundColor: `${color}24` }]}>
      <SymbolView name={symbol} size={15} weight="semibold" tintColor={color} />
    </View>
  );
}

export function SoonTag() {
  return (
    <View style={styles.soon}>
      <ThemedText style={styles.soonText}>Soon</ThemedText>
    </View>
  );
}

const ROW_PAD = 14;
const TILE = 30;

const styles = StyleSheet.create({
  page: { flex: 1, backgroundColor: Colors.background },
  safeArea: { flex: 1 },
  content: { gap: 22, paddingHorizontal: Spacing.three, paddingTop: Spacing.two },
  header: { gap: 6 },
  back: { flexDirection: 'row', alignItems: 'center', gap: 2, minHeight: 32, alignSelf: 'flex-start' },
  backText: { fontFamily: Fonts.bodyMedium, fontSize: 16, color: Colors.arc },
  pressed: { opacity: 0.6 },
  title: { fontSize: 30, lineHeight: 36, paddingHorizontal: Spacing.one },
  intro: { marginTop: -10, paddingHorizontal: Spacing.one },
  watching: { position: 'absolute', top: 0, right: Spacing.one, alignItems: 'flex-end' },
  bubble: {
    backgroundColor: Colors.text,
    borderRadius: Radius.md,
    paddingHorizontal: 11,
    paddingVertical: 6,
    maxWidth: 230,
  },
  bubbleText: { fontFamily: Fonts.bodyBold, fontSize: 13, lineHeight: 17, color: Colors.background },
  tail: {
    width: 0,
    height: 0,
    marginRight: 26,
    borderLeftWidth: 6,
    borderRightWidth: 6,
    borderTopWidth: 7,
    borderLeftColor: 'transparent',
    borderRightColor: 'transparent',
    borderTopColor: Colors.text,
  },
  flipped: { marginTop: -6, transform: [{ scaleX: -1 }] },
  group: { gap: Spacing.two },
  groupLabel: { paddingHorizontal: Spacing.one },
  groupFooter: { paddingHorizontal: Spacing.one, fontSize: 12, lineHeight: 17 },
  card: {
    backgroundColor: Colors.backgroundElement,
    borderWidth: 1,
    borderColor: Colors.border,
    borderRadius: Radius.lg,
    overflow: 'hidden',
  },
  dangerCard: { borderColor: `${Colors.danger}38` },
  divider: { height: 1, backgroundColor: Colors.border, marginLeft: ROW_PAD },
  dividerInset: { marginLeft: ROW_PAD + TILE + 12 },
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingHorizontal: ROW_PAD,
    paddingVertical: 12,
    minHeight: 52,
  },
  rowTall: { minHeight: 58 },
  rowPressed: { backgroundColor: Colors.backgroundSelected },
  rowText: { flex: 1, gap: 1 },
  rowTitle: { fontFamily: Fonts.body, fontSize: 15, lineHeight: 20 },
  action: { fontFamily: Fonts.bodyMedium },
  rowDetail: { fontFamily: Fonts.body, fontSize: 12, lineHeight: 16, color: Colors.textMuted },
  rowValue: { fontFamily: Fonts.body, fontSize: 14, lineHeight: 20, color: Colors.textSecondary },
  tile: {
    width: TILE,
    height: TILE,
    borderRadius: Radius.sm,
    alignItems: 'center',
    justifyContent: 'center',
  },
  soon: {
    paddingHorizontal: 7,
    paddingVertical: 2,
    borderRadius: Radius.pill,
    backgroundColor: Colors.backgroundSelected,
  },
  soonText: {
    fontFamily: Fonts.bodyBold,
    fontSize: 10,
    lineHeight: 13,
    letterSpacing: 0.6,
    textTransform: 'uppercase',
    color: Colors.textSecondary,
  },
});
