// The top of the home screen: the active companion in a night-sky habitat, with its
// name and Bond hearts. The player's own level lives in the top banner so the two
// never read as the same kind of progress. The name (with its swap chip) opens the
// companion picker; Customize opens the dressing room.
//
// The companion is alive: it has a mood (asleep / excited / happy / calm), talks about
// recent runs in a speech bubble, and reacts when petted. What it says is decided in
// lib/companion-chatter.ts.
import { router } from 'expo-router';
import { SymbolView } from 'expo-symbols';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withDelay,
  withTiming,
} from 'react-native-reanimated';

import { Companion } from '@/components/companion';
import {
  BUBBLE_OUT_MS,
  BUBBLE_TOP,
  HeartBurst,
  SleepyZs,
  Sparkles,
  SpeechBubble,
} from '@/components/companion-effects';
import { BondHearts, PrestigeStar } from '@/components/bond-hearts';
import { ThemedText } from '@/components/themed-text';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { HabitatSky, HabitatStage } from '@/components/habitat-scene';
import type {
  Aura,
  BondLogEntry,
  CompanionData,
  CompanionVariant,
  FeedItem,
  Habitat,
  Trinket,
  Wish,
} from '@/lib/api';
import {
  linesFor,
  moodFor,
  openingLine,
  pickLine,
  pickNews,
  tapLine,
} from '@/lib/companion-chatter';
import { deviceSetting } from '@/lib/device-settings';
import * as Haptics from '@/lib/haptics';

const OPENING_LINE_MS = 7000;
const TAP_LINE_MS = 4000;
// A tap at night wakes it this long before it dozes off again
const WAKE_MS = 6000;

// The habitat is compact while the companion is quiet and grows to fit the speech
// bubble. Everything inside is anchored to the bottom, so growing just reveals more
// sky and nothing in the scene shifts.
const HABITAT_HEIGHT = 245;
// The sprite sits this far above the habitat's bottom edge (styles.sprite)
const SPRITE_MARGIN = 18;
// Bubble tail length, and the gap between the tail's tip and the top of the head
const BUBBLE_TAIL = 8;
const HEAD_GAP = 8;
// The sky backdrop is drawn this tall so there's always sky to reveal
const SKY_HEIGHT = 380;
// Slow, soft in-and-out - the resize should feel like breathing, not snapping
const RESIZE = { duration: 420, easing: Easing.bezier(0.45, 0, 0.25, 1) };

type Props = {
  companion: CompanionData;
  variant?: CompanionVariant;
  celebrate: number;
  recent: FeedItem[];
  runs: BondLogEntry[];
  wish: Wish | null;
  habitat: Habitat;
  aura?: Aura | null;
  // Its expedition friend's name while they're away on one - it misses them
  friendAway?: string | null;
  onSwap: () => void;
};

export function CompanionHero({
  companion,
  variant,
  celebrate,
  recent,
  runs,
  wish,
  habitat,
  aura = null,
  friendAway = null,
  onSwap,
}: Props) {
  const showVariant = variant && variant.id !== 'original';

  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const tick = setInterval(() => setNow(new Date()), 60_000);
    return () => clearInterval(tick);
  }, []);

  // Runs only count as "ours" if this companion was along for them
  const myRuns = useMemo(() => runs.filter((r) => r.companion_id === companion.id), [runs, companion.id]);
  const news = useMemo(
    () =>
      pickNews(recent, myRuns, now, (event, traitId) => !!linesFor(companion, event, traitId).length),
    [recent, myRuns, now, companion.lines],
  );
  const mood = moodFor(news, recent, myRuns, now);

  const [wokenUntil, setWokenUntil] = useState(0);
  const asleep = mood === 'asleep' && wokenUntil <= now.getTime();

  const [line, setLine] = useState<string | null>(null);
  const [bubbleHeight, setBubbleHeight] = useState(0);
  const [hops, setHops] = useState(0);
  const [hearts, setHearts] = useState(0);
  const hideTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const say = (text: string | null, ms: number) => {
    if (hideTimer.current) clearTimeout(hideTimer.current);
    setLine(text);
    if (text) hideTimer.current = setTimeout(() => setLine(null), ms);
  };
  useEffect(() => () => {
    if (hideTimer.current) clearTimeout(hideTimer.current);
  }, []);

  // How much room the bubble needs below it: down to the top of the companion's actual
  // head, not its frame. Sprites have empty rows above the head (the Chicken ~17, the
  // Engram ~3), so measuring keeps the bubble the same distance above every companion.
  const bubbleClearance = useMemo(() => {
    const scale = Math.max(1, Math.round(192 / companion.width));
    const resting = companion.frames.filter((f) => f.name !== 'hop');
    const emptyRows = Math.min(
      ...resting.map((f) => {
        const first = f.rows.findIndex((row) => /[^.]/.test(row));
        return first === -1 ? companion.height : first;
      }),
    );
    const headTop = (companion.height - emptyRows) * scale + SPRITE_MARGIN;
    return BUBBLE_TOP + BUBBLE_TAIL + HEAD_GAP + headTop;
  }, [companion]);

  // Grow to fit the bubble while it's up. On the way out, wait for the bubble to
  // finish fading before closing, so the two never fight over the space.
  const reduceMotion = useReducedMotion();
  const habitatHeight = useSharedValue(HABITAT_HEIGHT);
  useEffect(() => {
    if (line && bubbleHeight) {
      const target = Math.max(HABITAT_HEIGHT, bubbleHeight + bubbleClearance);
      habitatHeight.value = reduceMotion ? target : withTiming(target, RESIZE);
    } else if (!line) {
      habitatHeight.value = reduceMotion
        ? HABITAT_HEIGHT
        : withDelay(BUBBLE_OUT_MS, withTiming(HABITAT_HEIGHT, RESIZE));
    }
  }, [line, bubbleHeight, bubbleClearance, reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps
  const habitatStyle = useAnimatedStyle(() => ({ height: habitatHeight.value }));

  // Opening line when the companion or its news changes, not on every refresh of the
  // same data. No hop: hops are for petting and celebrations, and excitement already
  // shows as sparkles. The wish loads separately and can arrive after this fires, so
  // it's read through a ref.
  const wishRef = useRef(wish);
  wishRef.current = wish;
  const newsKey = news ? `${news.event}:${news.at}` : 'none';
  // With speech bubbles off it only talks when you tap it (or a trinket)
  useEffect(() => {
    const t = setTimeout(() => {
      if (!deviceSetting('speechBubbles')) return;
      say(openingLine(companion, mood, news, wishRef.current, friendAway), OPENING_LINE_MS);
    }, 700);
    return () => clearTimeout(t);
  }, [companion.id, newsKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // A brand-new wish (the last one was just granted) is announced, and a wish that just
  // came true gets a nudge. Not on first load - the opening line covers that.
  const wishKey = wish ? `${wish.made_at}:${wish.complete}` : null;
  const prevWish = useRef<{ key: string | null; madeAt?: string }>({ key: null });
  useEffect(() => {
    const prev = prevWish.current;
    prevWish.current = { key: wishKey, madeAt: wish?.made_at };
    if (!prev.key || !wish || prev.key === wishKey || asleep) return;
    const isNew = prev.madeAt !== wish.made_at;
    const t = setTimeout(() => {
      if (!deviceSetting('speechBubbles')) return;
      if (isNew) say(wish.text, OPENING_LINE_MS);
      else if (wish.complete) say(pickLine(companion, 'wish_ready') ?? wish.text, OPENING_LINE_MS);
    }, 900);
    return () => clearTimeout(t);
  }, [wishKey]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!wokenUntil) return;
    const t = setTimeout(() => setNow(new Date()), Math.max(0, wokenUntil - Date.now()) + 50);
    return () => clearTimeout(t);
  }, [wokenUntil]);

  const onPress = () => {
    if (mood === 'asleep') {
      // Groggy for a moment, then back to sleep. No hearts - it's half asleep.
      Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Soft);
      setWokenUntil(Date.now() + WAKE_MS);
      setNow(new Date());
      say(pickLine(companion, 'asleep', {}, line), WAKE_MS - 500);
      return;
    }
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
    setHops((n) => n + 1);
    setHearts((n) => n + 1);
    say(tapLine(companion, news, wish, line, friendAway), TAP_LINE_MS);
  };

  const onTrinketPress = (trinket: Trinket) => {
    Haptics.selectionAsync();
    say(trinket.flavor, TAP_LINE_MS);
  };

  return (
    <View style={styles.card}>
      <Animated.View style={[styles.habitat, habitatStyle]}>
        <HabitatSky habitat={habitat} height={SKY_HEIGHT} />
        {asleep && <View pointerEvents="none" style={[StyleSheet.absoluteFill, styles.nightShade]} />}

        {/* Tapping the empty sky dismisses the speech bubble. Everything on top lets taps
            through (pointerEvents) except the companion, so it can still be petted. */}
        <Pressable
          style={StyleSheet.absoluteFill}
          onPress={() => say(null, 0)}
          disabled={!line}
          accessible={false}
        />

        {/* The scene itself (habitat-scene.tsx): fixed size, pinned to the bottom, so the
            scene stays put while the habitat resizes around it */}
        <HabitatStage
          habitat={habitat}
          height={HABITAT_HEIGHT}
          dim={asleep}
          display={companion.display}
          onTrinketPress={onTrinketPress}>
          <Sparkles key={`sparkle-${newsKey}`} active={mood === 'excited'} />
          <View pointerEvents="box-none" style={styles.sprite}>
            <Companion
              companion={companion}
              variant={variant}
              aura={aura}
              celebrate={celebrate + hops}
              onPress={onPress}
              asleep={asleep}
              happy={mood === 'happy' || mood === 'excited'}
            />
          </View>
          <SleepyZs active={asleep} />
          <HeartBurst burst={hearts} />
        </HabitatStage>

        <SpeechBubble text={line} onHeight={setBubbleHeight} onDismiss={() => say(null, 0)} />
      </Animated.View>

      <View style={styles.body}>
        <View style={styles.nameplate}>
          <View style={styles.nameText}>
            <Pressable
              onPress={onSwap}
              hitSlop={8}
              accessibilityRole="button"
              accessibilityLabel={`${companion.name}. Swap companion`}
              style={({ pressed }) => [styles.switcher, pressed && styles.pressedSoft]}>
              <ThemedText type="subtitle" numberOfLines={1} style={styles.shrink}>
                {companion.name}
              </ThemedText>
              {companion.bond.prestige > 0 && <PrestigeStar prestige={companion.bond.prestige} />}
              <View style={styles.swapChip}>
                <SymbolView
                  name={{ ios: 'arrow.left.arrow.right', android: 'swap_horiz', web: 'swap_horiz' }}
                  size={11}
                  weight="bold"
                  tintColor={Colors.arc}
                />
              </View>
            </Pressable>
            {showVariant && (
              <ThemedText type="small" themeColor="textSecondary" numberOfLines={1}>
                {variant.name}
              </ThemedText>
            )}
          </View>
          {/* router.push rather than <Link asChild>: Link's slot drops a function style, which
              lost a button's whole layout before */}
          <Pressable
            onPress={() => router.push('/customize')}
            hitSlop={8}
            accessibilityRole="button"
            accessibilityLabel={`Customize ${companion.name}`}
            style={({ pressed }) => [styles.customize, pressed && styles.pressed]}>
            <SymbolView
              name={{ ios: 'sparkles', android: 'auto_awesome', web: 'auto_awesome' }}
              size={14}
              weight="bold"
              tintColor={Colors.onArc}
            />
            <ThemedText type="smallBold" style={styles.customizeLabel}>
              Customize
            </ThemedText>
          </Pressable>
        </View>

        <BondHearts bond={companion.bond} inline spread showPrestige={false} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: Radius.xl,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: Colors.backgroundElement,
    overflow: 'hidden',
  },
  // Height is animated (see HABITAT_HEIGHT); clips the taller sky and stars above
  habitat: { height: HABITAT_HEIGHT, overflow: 'hidden' },
  nightShade: { backgroundColor: 'rgba(6, 7, 18, 0.35)' },
  sprite: { marginBottom: SPRITE_MARGIN },
  body: { padding: Spacing.three, paddingTop: Spacing.two, gap: Spacing.three },
  nameplate: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.three,
  },
  nameText: { flex: 1, minWidth: 0 },
  switcher: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two, alignSelf: 'flex-start' },
  shrink: { flexShrink: 1 },
  swapChip: {
    width: 22,
    height: 22,
    borderRadius: 11,
    alignItems: 'center',
    justifyContent: 'center',
    borderWidth: 1,
    borderColor: `${Colors.arc}55`,
    backgroundColor: `${Colors.arc}1A`,
  },
  // The one solid button on the card - arc, like the swap chip beside the name, so the
  // two read as the companion's controls (purple is for wishes, amber for rewards)
  customize: {
    flexDirection: 'row',
    gap: Spacing.one + 1,
    height: 32,
    paddingHorizontal: Spacing.two + 3,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: Radius.pill,
    backgroundColor: Colors.arc,
  },
  customizeLabel: { color: Colors.onArc },
  pressed: { opacity: 0.6, transform: [{ scale: 0.94 }] },
  pressedSoft: { opacity: 0.6 },
});
