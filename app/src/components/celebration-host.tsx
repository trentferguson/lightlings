// Checks for big moments when the app opens (and each time it comes back to the
// foreground) and plays them as a tap-through overlay: your level going up, a
// companion's Bond going up, or a seal completed. Smaller news (completions, bounties
// ready) lives on Home and is just acknowledged quietly here. Mounted once in the
// root layout.
import * as Haptics from '@/lib/haptics';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Modal, Pressable, StyleSheet, View } from 'react-native';
import Animated, {
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withDelay,
  withSequence,
  withSpring,
  withTiming,
} from 'react-native-reanimated';

import { Companion } from '@/components/companion';
import { Sparkles } from '@/components/companion-effects';
import { ThemedText } from '@/components/themed-text';
import { TrinketSprite } from '@/components/trinket-sprite';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { SealEmblem } from '@/components/ui/seal-emblem';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';
import { useAppResume } from '@/hooks/use-app-resume';
import { api, type Celebrations } from '@/lib/api';
import { onCelebrationCheck } from '@/lib/celebration-events';
import { ackFor, buildSteps, hasPending, type CelebrationStep } from '@/lib/celebration-steps';
import { deviceSetting, type DeviceSettings } from '@/lib/device-settings';

const SETTING = {
  level: 'celebrateLevel',
  bond: 'celebrateBond',
  seal: 'celebrateSeal',
} as const satisfies Record<CelebrationStep['kind'], keyof DeviceSettings>;

// Matches max_level in content/bond/bond.yaml - one heart per Bond level
const MAX_BOND = 10;

const REQUEST_DELAY_MS = 900;
// Background check while the app is open (JS pauses when it's backgrounded)
const POLL_MS = 2 * 60_000;

export function CelebrationHost() {
  const [queue, setQueue] = useState<{ payload: Celebrations; steps: CelebrationStep[] } | null>(null);
  const [index, setIndex] = useState(0);
  const [hop, setHop] = useState(0);
  const pop = useSharedValue(1);
  const reduceMotion = useReducedMotion();

  const check = useCallback(async () => {
    if (queue) return; // already celebrating
    try {
      const [payload, companions] = await Promise.all([api.celebrations(), api.companions()]);
      const steps = buildSteps(payload, companions).filter((s) => deviceSetting(SETTING[s.kind]));
      if (steps.length) {
        setIndex(0);
        setQueue({ payload, steps });
      } else if (hasPending(payload)) {
        await api.ackCelebrations(ackFor(payload));
      }
    } catch {
      // Celebrations are a nice-to-have; never block the app over them
    }
  }, [queue]);

  useEffect(() => {
    check();
    // Only on launch - resume is handled below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  useAppResume(check);

  // While the app is open: check when something asks (a sync, a wish or bounty claim, a
  // goal check-off) and every couple of minutes to catch the server's background syncs.
  // The short delay lets the action's own feedback (the hop, "+40 Bond") land before
  // the overlay covers it.
  const checkRef = useRef(check);
  checkRef.current = check;
  useEffect(() => {
    let pending: ReturnType<typeof setTimeout> | undefined;
    const unsubscribe = onCelebrationCheck(() => {
      if (pending) clearTimeout(pending);
      pending = setTimeout(() => checkRef.current(), REQUEST_DELAY_MS);
    });
    const poll = setInterval(() => checkRef.current(), POLL_MS);
    return () => {
      unsubscribe();
      clearInterval(poll);
      if (pending) clearTimeout(pending);
    };
  }, []);

  const step = queue?.steps[index];

  useEffect(() => {
    if (!step) return;
    Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    if (step.kind === 'level' || step.kind === 'seal') {
      setTimeout(() => Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Heavy), 180);
    }
    pop.value = reduceMotion
      ? 1
      : withSequence(withTiming(0.88, { duration: 0 }), withSpring(1, { damping: 12 }));
    // Let the card land before the companion jumps
    const t = setTimeout(() => setHop((n) => n + 1), 300);
    return () => clearTimeout(t);
  }, [step, pop, reduceMotion]);

  const popStyle = useAnimatedStyle(() => ({ transform: [{ scale: pop.value }] }));

  const advance = async () => {
    if (!queue) return;
    if (index < queue.steps.length - 1) {
      setIndex(index + 1);
      return;
    }
    const payload = queue.payload;
    setQueue(null);
    try {
      await api.ackCelebrations(ackFor(payload));
    } catch {
      // Not acknowledged -> it'll simply replay next time
    }
  };

  if (!queue || !step) return null;
  const last = index === queue.steps.length - 1;
  const accent =
    step.kind === 'level' ? Colors.accent : step.kind === 'seal' ? step.color : Colors.bond;

  return (
    <Modal transparent animationType="fade" visible onRequestClose={advance}>
      <Pressable style={styles.backdrop} onPress={advance} accessibilityLabel="Continue">
        <Animated.View style={[styles.card, popStyle]}>
          {/* The sky fades into the card instead of sitting in a window above it */}
          <View
            style={[
              styles.wash,
              {
                experimental_backgroundImage: `linear-gradient(180deg, ${accent}2E 0%, ${accent}0A 45%, rgba(25, 28, 43, 0) 75%)`,
              },
            ]}
          />
          <View
            style={[
              styles.wash,
              {
                experimental_backgroundImage: `radial-gradient(circle at 50% 46%, ${accent}47 0%, ${accent}0F 40%, rgba(25, 28, 43, 0) 66%)`,
              },
            ]}
          />

          {queue.steps.length > 1 && (
            <View style={styles.segments}>
              {queue.steps.map((s, i) => (
                <View
                  key={s.key}
                  style={[styles.segment, i <= index && { backgroundColor: accent }]}
                />
              ))}
            </View>
          )}

          <View style={[styles.stage, step.kind === 'seal' && styles.stageCentered]}>
            <Sparkles key={step.key} active />
            {step.kind === 'seal' ? (
              <SealEmblem art={step.art} color={step.color} size={150} />
            ) : (
              step.companion && (
                <Companion
                  key={`${step.key}-${step.companion.data.id}`}
                  companion={step.companion.data}
                  variant={step.companion.variant}
                  celebrate={hop}
                />
              )
            )}
          </View>

          <View style={styles.body}>
            {step.kind === 'level' ? (
              <LevelUp step={step} />
            ) : step.kind === 'seal' ? (
              <SealComplete step={step} />
            ) : (
              <BondUp step={step} />
            )}
          </View>

          <Rewards step={step} accent={accent} />

          <ThemedText style={styles.footer}>Tap anywhere to {last ? 'close' : 'continue'}</ThemedText>
        </Animated.View>
      </Pressable>
    </Modal>
  );
}

function LevelUp({ step }: { step: Extract<CelebrationStep, { kind: 'level' }> }) {
  const jumped = step.to - step.from;
  return (
    <>
      <View style={styles.levelRow}>
        <ThemedText style={[styles.headline, { color: Colors.accent }]}>Level</ThemedText>
        <ThemedText type="pixelLarge" themeColor="accent" style={styles.levelNumber}>
          {step.to}
        </ThemedText>
      </View>
      <ThemedText style={styles.subline}>
        {jumped > 1 ? `Up ${jumped} levels since you last looked` : `Up from level ${step.from}`}
      </ThemedText>
    </>
  );
}

function SealComplete({ step }: { step: Extract<CelebrationStep, { kind: 'seal' }> }) {
  return (
    <>
      <ThemedText style={[styles.headline, { color: step.color }]}>Seal complete!</ThemedText>
      <ThemedText style={styles.subline}>{`Every ${step.name} triumph done`}</ThemedText>
    </>
  );
}

function BondUp({ step }: { step: Extract<CelebrationStep, { kind: 'bond' }> }) {
  return (
    <>
      <ThemedText style={[styles.headline, { color: Colors.bond }]}>Bond up!</ThemedText>
      <ThemedText style={styles.subline}>{`${step.companionName} reached Bond ${step.to}`}</ThemedText>
      <View style={styles.hearts}>
        {Array.from({ length: MAX_BOND }, (_, i) => (
          <NewHeart key={i} filled={i < step.to} isNew={i === step.to - 1} />
        ))}
      </View>
    </>
  );
}

// What the moment unlocked, one row each. Nothing unlocked, no slot.
function Rewards({ step, accent }: { step: CelebrationStep; accent: string }) {
  const rows =
    step.kind === 'bond'
      ? step.newSkins.map((skin) => ({
          key: skin.name,
          label: 'New skin',
          title: skin.name,
          color: Colors.text,
          art: step.companion && (
            <Companion companion={step.companion.data} variant={skin.variant} scale={1} still />
          ),
        }))
      : step.kind === 'seal'
        ? [
            {
              key: step.title,
              label: 'Title to wear',
              title: step.title,
              color: step.color,
              art: <SealEmblem art={step.art} color={step.color} size={34} />,
            },
          ]
        : [
            ...step.unlocked.map((u) => ({
              key: u.name,
              label: 'New companion',
              title: u.name,
              color: Colors.text,
              art: u.data && <Companion companion={u.data} scale={1} still />,
            })),
            ...step.gifts.map((t) => ({
              key: t.id,
              label: 'Level gift',
              title: t.name,
              color: t.color,
              art: <TrinketSprite trinket={t} scale={3} />,
            })),
          ];
  if (!rows.length) return null;
  return (
    <View style={styles.rewards}>
      {rows.map((row) => (
        <View key={row.key} style={styles.reward}>
          <View style={[styles.rewardArt, { backgroundColor: `${accent}1F` }]}>{row.art}</View>
          <View style={styles.rewardText}>
            <ThemedText type="label" themeColor="textMuted">
              {row.label}
            </ThemedText>
            <ThemedText style={[styles.rewardTitle, { color: row.color }]} numberOfLines={1}>
              {row.title}
            </ThemedText>
          </View>
        </View>
      ))}
    </View>
  );
}

function NewHeart({ filled, isNew }: { filled: boolean; isNew: boolean }) {
  const reduceMotion = useReducedMotion();
  const scale = useSharedValue(isNew && !reduceMotion ? 0 : 1);
  useEffect(() => {
    if (!isNew || reduceMotion) return;
    scale.value = withDelay(450, withSpring(1, { damping: 7, stiffness: 180 }));
  }, [isNew, reduceMotion]); // eslint-disable-line react-hooks/exhaustive-deps
  const style = useAnimatedStyle(() => ({ transform: [{ scale: scale.value }] }));

  if (!isNew) return <PixelHeart fill={filled ? 1 : 0} scale={3} />;
  return (
    <View>
      {/* Empty slot underneath, so the row doesn't jump while it pops */}
      <PixelHeart fill={0} scale={3} />
      <Animated.View style={[StyleSheet.absoluteFill, style]}>
        <PixelHeart fill={1} scale={3} />
      </Animated.View>
    </View>
  );
}

const styles = StyleSheet.create({
  backdrop: {
    flex: 1,
    backgroundColor: 'rgba(6, 7, 18, 0.78)',
    alignItems: 'center',
    justifyContent: 'center',
    padding: Spacing.four,
  },
  card: {
    width: '100%',
    maxWidth: 340,
    borderRadius: Radius.xl + 4,
    borderWidth: 1,
    borderColor: 'rgba(236, 234, 244, 0.09)',
    backgroundColor: Colors.backgroundElement,
    overflow: 'hidden',
  },
  wash: { position: 'absolute', top: 0, left: 0, right: 0, height: 340 },
  segments: { flexDirection: 'row', gap: Spacing.one, paddingHorizontal: Spacing.three, paddingTop: 14 },
  segment: { flex: 1, height: 3, borderRadius: 2, backgroundColor: 'rgba(236, 234, 244, 0.16)' },
  stage: { height: 210, alignItems: 'center', justifyContent: 'flex-end' },
  stageCentered: { justifyContent: 'center', paddingTop: Spacing.three },
  body: { alignItems: 'center', gap: Spacing.one + 2, paddingHorizontal: Spacing.four, paddingTop: Spacing.three },
  headline: { fontFamily: Fonts.heading, fontSize: 30, lineHeight: 36, letterSpacing: -0.6, textAlign: 'center' },
  subline: {
    fontFamily: Fonts.bodyMedium,
    fontSize: 15,
    lineHeight: 20,
    color: Colors.textSecondary,
    textAlign: 'center',
  },
  levelRow: { flexDirection: 'row', alignItems: 'baseline', gap: Spacing.two + 2 },
  levelNumber: { fontSize: 56, lineHeight: 56 },
  hearts: { flexDirection: 'row', gap: 5, marginTop: Spacing.two, marginBottom: Spacing.one },
  rewards: { gap: Spacing.two, marginHorizontal: Spacing.three, marginTop: Spacing.three + 2 },
  reward: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.two + 4,
    padding: Spacing.two + 2,
    borderRadius: Radius.lg,
    backgroundColor: Colors.background,
  },
  // Sprites are 64pt at scale 1; the tile crops their empty edges
  rewardArt: {
    width: 52,
    height: 52,
    borderRadius: Radius.md,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
  rewardText: { flex: 1, gap: 2 },
  rewardTitle: { fontFamily: Fonts.heading, fontSize: 16, lineHeight: 20 },
  footer: {
    fontFamily: Fonts.bodyMedium,
    fontSize: 13,
    lineHeight: 18,
    color: Colors.textMuted,
    textAlign: 'center',
    padding: Spacing.three + 2,
  },
});
