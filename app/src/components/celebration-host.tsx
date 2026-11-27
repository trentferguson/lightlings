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
import { PixelHeart } from '@/components/ui/pixel-heart';
import { SealEmblem } from '@/components/ui/seal-emblem';
import { Colors, Radius, Spacing } from '@/constants/theme';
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
        <Animated.View style={[styles.card, { borderColor: `${accent}55` }, popStyle]}>
          <View style={styles.window}>
            <View style={[StyleSheet.absoluteFill, styles.sky]} />
            <View
              style={[
                StyleSheet.absoluteFill,
                step.kind === 'level'
                  ? styles.glowGold
                  : step.kind === 'seal'
                    ? {
                        experimental_backgroundImage: `radial-gradient(circle at 50% 50%, ${step.color}3D 0%, ${step.color}0F 40%, rgba(25, 28, 43, 0) 68%)`,
                      }
                    : styles.glowPink,
              ]}
            />
            <Sparkles key={step.key} active />
            {step.kind === 'seal' && (
              <View style={styles.emblem}>
                <SealEmblem art={step.art} color={step.color} size={128} />
              </View>
            )}
            {step.kind !== 'seal' && step.companion && (
              <Companion
                key={`${step.key}-${step.companion.data.id}`}
                companion={step.companion.data}
                variant={step.companion.variant}
                celebrate={hop}
              />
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

          <View style={styles.footer}>
            {queue.steps.length > 1 && (
              <View style={styles.dots}>
                {queue.steps.map((s, i) => (
                  <View key={s.key} style={[styles.dot, i === index && { backgroundColor: accent }]} />
                ))}
              </View>
            )}
            <ThemedText type="small" themeColor="textMuted">
              Tap to {last ? 'close' : 'continue'}
            </ThemedText>
          </View>
        </Animated.View>
      </Pressable>
    </Modal>
  );
}

function LevelUp({ step }: { step: Extract<CelebrationStep, { kind: 'level' }> }) {
  const jumped = step.to - step.from;
  return (
    <>
      <ThemedText type="label" themeColor="accent">
        Level up!
      </ThemedText>
      <View style={styles.levelRow}>
        <ThemedText type="label" themeColor="accent" style={styles.levelLabel}>
          LV
        </ThemedText>
        <ThemedText type="pixelLarge" themeColor="accent" style={styles.levelNumber}>
          {step.to}
        </ThemedText>
      </View>
      {jumped > 1 && (
        <ThemedText type="small" themeColor="textSecondary">
          Up {jumped} levels since you last looked
        </ThemedText>
      )}
      {step.unlocked.length > 0 && (
        <ThemedText type="smallBold" themeColor="text" style={styles.center}>
          {step.unlocked.join(' and ')} joined you! Equip {step.unlocked.length > 1 ? 'them' : 'it'}{' '}
          from the collection.
        </ThemedText>
      )}
    </>
  );
}

function SealComplete({ step }: { step: Extract<CelebrationStep, { kind: 'seal' }> }) {
  return (
    <>
      <ThemedText type="label" style={{ color: step.color }}>
        Seal complete!
      </ThemedText>
      <ThemedText type="subtitle" style={styles.center}>
        {step.name}
      </ThemedText>
      <ThemedText type="small" themeColor="textSecondary" style={styles.center}>
        Title earned:{' '}
        <ThemedText type="smallBold" style={{ color: step.color }}>
          {step.title}
        </ThemedText>
        . Wear it from the Triumphs tab.
      </ThemedText>
    </>
  );
}

function BondUp({ step }: { step: Extract<CelebrationStep, { kind: 'bond' }> }) {
  return (
    <>
      <ThemedText type="label" themeColor="bond">
        Bond up!
      </ThemedText>
      <ThemedText type="subtitle" style={styles.center}>
        {step.companionName}
      </ThemedText>
      <View style={styles.hearts}>
        {Array.from({ length: MAX_BOND }, (_, i) => (
          <NewHeart key={i} filled={i < step.to} isNew={i === step.to - 1} />
        ))}
      </View>
      {step.newColors.length > 0 && (
        <ThemedText type="smallBold" themeColor="bond" style={styles.center}>
          New skin{step.newColors.length > 1 ? 's' : ''}: {step.newColors.join(', ')}
        </ThemedText>
      )}
    </>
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

  if (!isNew) return <PixelHeart fill={filled ? 1 : 0} scale={2} />;
  return (
    <View>
      {/* Empty slot underneath, so the row doesn't jump while it pops */}
      <PixelHeart fill={0} scale={2} />
      <Animated.View style={[StyleSheet.absoluteFill, style]}>
        <PixelHeart fill={1} scale={2} />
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
    borderRadius: Radius.xl,
    borderWidth: 1,
    backgroundColor: Colors.backgroundElement,
    overflow: 'hidden',
  },
  window: { height: 230, alignItems: 'center', justifyContent: 'flex-end', paddingBottom: Spacing.two },
  sky: {
    experimental_backgroundImage: 'linear-gradient(180deg, #1C2245 0%, #1A1D33 70%, #191C2B 100%)',
  },
  glowGold: {
    experimental_backgroundImage:
      'radial-gradient(circle at 50% 62%, rgba(250, 188, 77, 0.24) 0%, rgba(250, 188, 77, 0.06) 40%, rgba(25, 28, 43, 0) 68%)',
  },
  glowPink: {
    experimental_backgroundImage:
      'radial-gradient(circle at 50% 62%, rgba(255, 143, 177, 0.24) 0%, rgba(255, 143, 177, 0.06) 40%, rgba(25, 28, 43, 0) 68%)',
  },
  emblem: { marginBottom: Spacing.five },
  body: { alignItems: 'center', gap: Spacing.two, paddingHorizontal: Spacing.four, paddingTop: Spacing.three },
  center: { textAlign: 'center' },
  levelRow: { flexDirection: 'row', alignItems: 'baseline', gap: Spacing.two },
  levelLabel: { fontSize: 14, lineHeight: 18 },
  levelNumber: { fontSize: 66, lineHeight: 70 },
  hearts: { flexDirection: 'row', gap: 4, marginVertical: Spacing.one },
  footer: { alignItems: 'center', gap: Spacing.two, padding: Spacing.three, paddingTop: Spacing.three },
  dots: { flexDirection: 'row', gap: Spacing.two },
  dot: { width: 6, height: 6, backgroundColor: Colors.backgroundSelected },
});
