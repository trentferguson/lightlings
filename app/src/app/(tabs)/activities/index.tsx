import { useLocalSearchParams } from 'expo-router';
import { type ComponentRef, Fragment, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { GestureDetector, usePanGesture } from 'react-native-gesture-handler';
import Animated, { FadeInLeft, FadeInRight } from 'react-native-reanimated';

import { CampaignCard } from '@/components/campaign-card';
import { ContentRow, ROW_RESIZE } from '@/components/content-row';
import { GoalRung } from '@/components/goal-rung';
import { ThemedText } from '@/components/themed-text';
import { Card } from '@/components/ui/card';
import { GroupLabel } from '@/components/ui/group-label';
import { Screen } from '@/components/ui/screen';
import { ProgressSummary, ScreenTitle, sumProgress } from '@/components/ui/screen-title';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import { useGoalToggle } from '@/hooks/use-goal-toggle';
import { api, type Content, type Goal } from '@/lib/api';
import { selectionAsync } from '@/lib/haptics';

// Every kind of trackable content on one page, one pill per kind. Roughly biggest to
// smallest; Dungeons first since it's the one you'll open most.
const SECTIONS = [
  { kind: 'dungeon', label: 'Dungeons' },
  { kind: 'campaign', label: 'Campaigns' },
  { kind: 'exotic_mission', label: 'Exotics' },
  { kind: 'lost_sector', label: 'Lost Sectors' },
  { kind: 'solo_op', label: 'Solo Ops' },
  { kind: 'distortion', label: 'Distortions' },
] as const;

type Kind = (typeof SECTIONS)[number]['kind'];
type ActivitiesData = Record<Kind, Content[]>;

const isKind = (value: unknown): value is Kind => SECTIONS.some((s) => s.kind === value);
const indexOf = (kind: Kind) => SECTIONS.findIndex((s) => s.kind === kind);

// A swipe this far, or a quick flick, switches sections
const SWIPE_DISTANCE = 60;
const SWIPE_VELOCITY = 500;

// Module-level so useApiData gets a stable fetcher. Everything loads together so
// switching pills is instant and every pill's count is filled in.
async function fetchActivities(): Promise<ActivitiesData> {
  const lists = await Promise.all(SECTIONS.map((s) => api.byKind(s.kind)));
  return Object.fromEntries(SECTIONS.map((s, i) => [s.kind, lists[i]])) as ActivitiesData;
}

export default function ActivitiesScreen() {
  const activities = useApiData(fetchActivities);
  const { busyGoalId, error: toggleError, toggle } = useGoalToggle(activities.reloadQuietly);

  // Other screens can open a specific pill: /activities?section=lost_sector.
  // Otherwise the tab stays mounted, so it reopens on the last pill you picked.
  const { section: requested } = useLocalSearchParams<{ section?: string }>();
  const [section, setSectionState] = useState<Kind>(isKind(requested) ? requested : 'dungeon');
  // Which way the new section slides in: from the side it sits on in the pill row
  const [direction, setDirection] = useState<'left' | 'right'>('right');
  const setSection = (next: Kind) => {
    setDirection(indexOf(next) < indexOf(section) ? 'left' : 'right');
    setSectionState(next);
  };
  // Follow a new ?section= during render (React's pattern for state that tracks a
  // prop), rather than in an effect that renders twice
  const [lastRequested, setLastRequested] = useState(requested);
  if (requested !== lastRequested) {
    setLastRequested(requested);
    if (isKind(requested)) setSection(requested);
  }

  const items = activities.data?.[section] ?? [];

  // Swipe left/right through the pills. Horizontal only, so vertical scrolling and
  // pull-to-refresh keep working; no wrap-around at either end.
  const swipe = usePanGesture({
    activeOffsetX: [-20, 20],
    failOffsetY: [-15, 15],
    runOnJS: true,
    onDeactivate: (e) => {
      if (e.canceled) return;
      const step =
        e.translationX < -SWIPE_DISTANCE || e.velocityX < -SWIPE_VELOCITY
          ? 1
          : e.translationX > SWIPE_DISTANCE || e.velocityX > SWIPE_VELOCITY
            ? -1
            : 0;
      const next = SECTIONS[indexOf(section) + step];
      if (step === 0 || !next) return;
      selectionAsync();
      setSection(next.kind);
    },
  });

  return (
    <Screen refreshing={activities.refreshing} onRefresh={activities.reload}>
      <ScreenTitle title="Activities" />

      <SectionPicker selected={section} onSelect={setSection} />

      <GestureDetector gesture={swipe}>
        <Animated.View
          // Remounts per section so the slide-in plays on every switch
          key={section}
          entering={(direction === 'right' ? FadeInRight : FadeInLeft).duration(180)}
          style={styles.sectionBody}>
          {activities.data && <ProgressSummary progress={sumProgress(items)} />}

          {activities.loading && <ActivityIndicator color={Colors.textSecondary} />}
          {(activities.error || toggleError) && (
            <ThemedText type="small" themeColor="danger">
              {activities.error ?? toggleError}
            </ThemedText>
          )}

          {section === 'campaign' &&
            items.map((campaign) => <CampaignCard key={campaign.id} campaign={campaign} />)}

          {(section === 'dungeon' || section === 'exotic_mission') && items.length > 0 && (
            <Animated.View layout={ROW_RESIZE}>
              <Card style={styles.listCard}>
                {items.map((item, i) => (
                  <ContentRow
                    key={item.id}
                    content={item}
                    busyGoalId={busyGoalId}
                    onToggle={toggle}
                    separated={i > 0}
                  />
                ))}
              </Card>
            </Animated.View>
          )}

          {section === 'lost_sector' &&
            groupByLocation(items).map(([location, sectors]) => (
              <Fragment key={location}>
                <Animated.View layout={ROW_RESIZE}>
                  <GroupLabel>{location}</GroupLabel>
                </Animated.View>
                <Animated.View layout={ROW_RESIZE}>
                  <Card style={styles.listCard}>
                    {sectors.map((item, i) => (
                      <ContentRow
                        key={item.id}
                        content={item}
                        busyGoalId={busyGoalId}
                        onToggle={toggle}
                        showSubtitle={false}
                        separated={i > 0}
                      />
                    ))}
                  </Card>
                </Animated.View>
              </Fragment>
            ))}

          {(section === 'solo_op' || section === 'distortion') && items.length > 0 && (
            <SingleGoalList items={items} busyGoalId={busyGoalId} onToggle={toggle} />
          )}
        </Animated.View>
      </GestureDetector>
    </Screen>
  );
}

// Section tabs: plain names, the picked one on a raised pill. No counts here - the
// progress line underneath is the picked section's.
function SectionPicker({
  selected,
  onSelect,
}: {
  selected: Kind;
  onSelect: (kind: Kind) => void;
}) {
  // Keep the picked pill on screen - swiping can pick one that's scrolled off the edge
  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null);
  const pillX = useRef<Partial<Record<Kind, number>>>({});
  const scrollToPill = (kind: Kind, animated: boolean) => {
    const x = pillX.current[kind];
    if (x !== undefined)
      scrollRef.current?.scrollTo({ x: Math.max(0, x - Spacing.five), animated });
  };
  useEffect(() => {
    scrollToPill(selected, true);
  }, [selected]);

  return (
    <ScrollView
      ref={scrollRef}
      horizontal
      showsHorizontalScrollIndicator={false}
      // Bleed to the screen edges so pills scroll under the side padding
      style={styles.pickerScroll}
      contentContainerStyle={styles.picker}>
      {SECTIONS.map(({ kind, label }) => {
        const active = kind === selected;
        return (
          <Pressable
            key={kind}
            onPress={() => onSelect(kind)}
            onLayout={(e) => {
              pillX.current[kind] = e.nativeEvent.layout.x;
              // Opened straight onto a later pill (?section=)
              if (active) scrollToPill(kind, false);
            }}
            accessibilityRole="tab"
            accessibilityState={{ selected: active }}
            style={({ pressed }) => [styles.chip, active && styles.chipActive, pressed && styles.pressed]}>
            <ThemedText type="smallBold" themeColor={active ? 'text' : 'textSecondary'}>
              {label}
            </ThemedText>
          </Pressable>
        );
      })}
    </ScrollView>
  );
}

// Solo Ops and Distortions have a single goal each, so one row per item in a
// shared card reads better than a card per item
function SingleGoalList({
  items,
  busyGoalId,
  onToggle,
}: {
  items: Content[];
  busyGoalId: string | null;
  onToggle: (goal: Goal) => void;
}) {
  const rows = items.flatMap((item) => item.goals.map((goal) => ({ item, goal })));
  return (
    <Card style={styles.listCard}>
      {rows.map(({ item, goal }, i) => (
        <View key={goal.id} style={i > 0 && styles.separated}>
          <GoalRung
            goal={goal}
            label={item.name}
            detail={item.location}
            busy={busyGoalId === goal.id}
            onPress={() => onToggle(goal)}
          />
        </View>
      ))}
    </Card>
  );
}

function groupByLocation(items: Content[]): [string, Content[]][] {
  const groups = new Map<string, Content[]>();
  for (const item of items) {
    const key = item.location ?? 'Other';
    groups.set(key, [...(groups.get(key) ?? []), item]);
  }
  return [...groups.entries()];
}

const styles = StyleSheet.create({
  pickerScroll: { marginHorizontal: -Spacing.three, flexGrow: 0 },
  // Padded so the picked pill's text lines up with the screen title
  picker: { gap: Spacing.one, paddingHorizontal: Spacing.two },
  chip: {
    paddingVertical: Spacing.two,
    paddingHorizontal: Spacing.three - 4,
    borderRadius: Radius.pill,
  },
  chipActive: { backgroundColor: Colors.backgroundSelected },
  pressed: { opacity: 0.7 },
  // Matches Screen's gap, which no longer reaches inside this wrapper. The min height
  // gives short sections some room to swipe on.
  sectionBody: { gap: Spacing.three, minHeight: 400 },
  listCard: { gap: 0, paddingVertical: Spacing.one },
  separated: { borderTopWidth: 1, borderTopColor: Colors.border },
});
