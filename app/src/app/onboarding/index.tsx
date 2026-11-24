// Step 1: the first sync. A veteran's history takes a minute or two; the server keeps
// going if the app closes, and starting again just follows the same sync.
import { router } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import Animated, {
  Easing,
  useAnimatedStyle,
  useReducedMotion,
  useSharedValue,
  withRepeat,
  withTiming,
} from 'react-native-reanimated';
import Svg, { Circle, Path } from 'react-native-svg';

import { OnboardingPage, Speaking } from '@/components/onboarding';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { PillButton } from '@/components/ui/pill-button';
import { Colors, Fonts, Radius, Spacing } from '@/constants/theme';
import { ApiError, type SyncRun } from '@/lib/api';
import { runSync } from '@/lib/sync';

type Phase = 'running' | 'done' | 'error';

export default function FirstSyncScreen() {
  const [phase, setPhase] = useState<Phase>('running');
  const [run, setRun] = useState<SyncRun | null>(null);
  const [error, setError] = useState<string | null>(null);
  const started = useRef(false);

  const start = useCallback(async () => {
    setPhase('running');
    setError(null);
    try {
      const finished = await runSync(setRun);
      setRun(finished);
      if (finished.status === 'error') {
        setError(syncError(finished));
        setPhase('error');
      } else {
        setPhase('done');
      }
    } catch (e) {
      setError(
        e instanceof ApiError && e.code === 'bungie_reauth_required'
          ? 'Bungie wants you to sign in again.'
          : e instanceof Error
            ? e.message
            : String(e),
      );
      setPhase('error');
    }
  }, []);

  useEffect(() => {
    // Once, even under React's double-mount in development
    if (started.current) return;
    started.current = true;
    start();
  }, [start]);

  const target = run?.activities_added ?? 0;
  // Counts up toward each poll's number instead of jumping a page (250) at a time
  const activities = useCountUp(target);
  const count = activities.toLocaleString('en-US');
  const line =
    phase === 'done'
      ? activities > 500
        ? 'All done! You have quite the story.'
        : 'All done!'
      : phase === 'error'
        ? 'Hmm, that didn’t work.'
        : activities > 3000
          ? 'So. Many. Lost Sectors.'
          : 'Ooh, let me see...';

  return (
    <OnboardingPage
      footer={
        phase === 'done' ? (
          <PillButton label="Continue" onPress={() => router.push('/onboarding/start')} />
        ) : phase === 'error' ? (
          <PillButton label="Try again" onPress={start} />
        ) : (
          <ThemedText type="small" themeColor="textMuted" style={styles.center}>
            You can close the app. Your companion keeps reading, and everything will be here
            when you&apos;re back.
          </ThemedText>
        )
      }>
      <View style={styles.heading}>
        <ThemedText type="subtitle" style={styles.center}>
          Reading your Destiny history
        </ThemedText>
        <ThemedText themeColor="textSecondary" style={styles.center}>
          The first time takes a minute or two. You&apos;ve been busy, Guardian.
        </ThemedText>
      </View>

      <Speaking line={line} />

      <Card style={styles.stages}>
        <Stage title="Connected to Bungie" state="done" />
        <Stage
          title="Activity history"
          detail={
            phase === 'running'
              ? `${count} activities so far`
              : `${count} ${activities === 1 ? 'activity' : 'activities'}`
          }
          state={phase === 'running' ? 'active' : phase === 'done' ? 'done' : 'failed'}
        />
        <Stage
          title="Matching your checklist"
          detail={phase === 'done' ? 'Done' : 'Dungeons, exotic missions, lost sectors...'}
          state={phase === 'done' ? 'done' : 'waiting'}
        />
        {phase === 'running' && <IndeterminateBar />}
        {phase === 'done' && <View style={[styles.track, styles.trackDone]} />}
      </Card>

      {error && (
        <ThemedText type="small" themeColor="danger" style={styles.center}>
          {error}
        </ThemedText>
      )}
    </OnboardingPage>
  );
}

const TICK_MS = 40;

// Closes a fraction of the gap every tick: fast after a big jump, easing in as it
// arrives, and still moving when the next poll raises the target again
function useCountUp(target: number): number {
  const reduceMotion = useReducedMotion();
  const [shown, setShown] = useState(target);
  useEffect(() => {
    if (reduceMotion) return;
    const timer = setInterval(() => {
      setShown((current) => {
        if (current >= target) {
          clearInterval(timer);
          return target;
        }
        return current + Math.max(1, Math.ceil((target - current) * 0.08));
      });
    }, TICK_MS);
    return () => clearInterval(timer);
  }, [target, reduceMotion]);
  return reduceMotion ? target : Math.min(shown, target);
}

function syncError(run: SyncRun): string {
  if (run.error_code === 'bungie_reauth_required') return 'Bungie wants you to sign in again.';
  if (run.error_code === 'bungie_maintenance') {
    return "Bungie is down for maintenance. Try again once it's back.";
  }
  if (run.error_code === 'bungie_error') {
    return "Bungie didn't answer. It might be down for maintenance, so try again in a bit.";
  }
  return 'Something went wrong reading your history. Try again in a bit.';
}

type StageState = 'done' | 'active' | 'waiting' | 'failed';

const STAGE_LABELS: Record<StageState, string> = {
  done: 'Done',
  active: 'In progress',
  waiting: 'Waiting',
  failed: 'Failed',
};

function Stage({ title, detail, state }: { title: string; detail?: string; state: StageState }) {
  return (
    <View
      style={styles.stage}
      accessible
      accessibilityLabel={`${title}, ${STAGE_LABELS[state]}${detail ? `. ${detail}` : ''}`}>
      <View style={styles.stageMark}>
        <StageMark state={state} />
      </View>
      <View style={styles.stageText}>
        <ThemedText
          style={[styles.stageTitle, { color: state === 'waiting' ? Colors.textMuted : Colors.text }]}>
          {title}
        </ThemedText>
        {detail && <ThemedText style={styles.stageDetail}>{detail}</ThemedText>}
      </View>
    </View>
  );
}

// A ringed check when done (an X if it failed), a haloed ring while running, a small
// grey ring while waiting
function StageMark({ state }: { state: StageState }) {
  if (state === 'active') {
    return (
      <View style={styles.activeHalo}>
        <View style={styles.activeRing} />
      </View>
    );
  }
  if (state === 'waiting') return <View style={styles.waitingRing} />;
  const color = state === 'failed' ? Colors.danger : Colors.accent;
  return (
    <Svg width={22} height={22} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={2.4}
      strokeLinecap="round" strokeLinejoin="round">
      <Circle cx={12} cy={12} r={10} strokeOpacity={0.35} />
      <Path d={state === 'failed' ? 'M8.5 8.5l7 7M15.5 8.5l-7 7' : 'M7.5 12.5l3 3 6-6.5'} />
    </Svg>
  );
}

// Bungie doesn't say how much history there is, so no percentage: just "still going"
function IndeterminateBar() {
  const reduceMotion = useReducedMotion();
  const x = useSharedValue(0);
  const width = useSharedValue(0);
  useEffect(() => {
    if (reduceMotion) return;
    x.value = withRepeat(withTiming(1, { duration: 1400, easing: Easing.inOut(Easing.quad) }), -1);
  }, [reduceMotion, x]);
  // The bar is 40% of the track: from fully off the left edge to fully off the right
  const slide = useAnimatedStyle(() => ({
    transform: [{ translateX: width.value * (-0.4 + x.value * 1.4) }],
  }));
  return (
    <View
      style={styles.track}
      onLayout={(e) => {
        width.value = e.nativeEvent.layout.width;
      }}
      accessibilityLabel="Still reading"
      accessibilityRole="progressbar">
      <Animated.View style={[styles.bar, reduceMotion ? styles.barStill : slide]} />
    </View>
  );
}

const styles = StyleSheet.create({
  center: { textAlign: 'center' },
  heading: { gap: Spacing.two },
  stages: { gap: Spacing.three, padding: 18 },
  stage: { flexDirection: 'row', alignItems: 'flex-start', gap: Spacing.three - 4 },
  stageMark: {
    width: 22,
    height: 22,
    marginTop: 1,
    alignItems: 'center',
    justifyContent: 'center',
  },
  activeHalo: {
    width: 22,
    height: 22,
    borderRadius: Radius.pill,
    backgroundColor: `${Colors.arc}26`,
    alignItems: 'center',
    justifyContent: 'center',
  },
  activeRing: {
    width: 14,
    height: 14,
    borderRadius: Radius.pill,
    borderWidth: 2,
    borderColor: Colors.arc,
    backgroundColor: Colors.backgroundElement,
  },
  waitingRing: {
    width: 12,
    height: 12,
    borderRadius: Radius.pill,
    borderWidth: 2,
    borderColor: '#3A3F57',
  },
  stageText: { flex: 1, gap: 2 },
  stageTitle: { fontFamily: Fonts.bodyBold, fontSize: 15, lineHeight: 21 },
  stageDetail: { fontFamily: Fonts.body, fontSize: 13, lineHeight: 18, color: Colors.textMuted },
  trackDone: { backgroundColor: Colors.accent },
  track: {
    height: 4,
    borderRadius: Radius.pill,
    backgroundColor: Colors.backgroundSelected,
    overflow: 'hidden',
  },
  bar: { width: '40%', height: '100%', borderRadius: Radius.pill, backgroundColor: Colors.arc },
  barStill: { width: '100%', opacity: 0.5 },
});
