// The active companion's dressing room: preview it, pick its skin and habitat, set out
// the trinkets it shows off, and see how its Bond is growing. Skins unlock by Bond,
// habitats by player level; locked ones can be tried on in the preview. Trinkets go on
// right in the preview: tap a "+" beside the companion (or a trinket already there) to
// pick from your shelf. At max Bond it can be prestiged here. (Choosing *which*
// companion is the picker sheet on Home - companion-sheet.tsx.)
import * as Haptics from 'expo-haptics';
import { Stack } from 'expo-router';
import { type ReactNode, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { BondHearts } from '@/components/bond-hearts';
import { BondLog } from '@/components/bond-log';
import { Companion } from '@/components/companion';
import { DisplaySlots } from '@/components/display-slots';
import { BestFriend, bestFriendOf } from '@/components/friendship';
import { NameEditor } from '@/components/name-editor';
import { FALLBACK_HABITAT, HabitatSky, HabitatStage } from '@/components/habitat-scene';
import { PrestigeCard } from '@/components/prestige-card';
import { ThemedText } from '@/components/themed-text';
import { TrinketSheet } from '@/components/trinket-sheet';
import { Card } from '@/components/ui/card';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelPerk } from '@/components/ui/pixel-perk';
import { PixelStar } from '@/components/ui/pixel-star';
import { Screen } from '@/components/ui/screen';
import { SectionHeader } from '@/components/ui/section-header';
import { Tag } from '@/components/ui/tag';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import {
  api,
  type CompanionData,
  type CompanionVariant,
  type DisplaySpot,
  type Habitat,
  type Trait,
  type Trinket,
} from '@/lib/api';

const SWATCH_SCALE = 1;
const GRID_GAP = 10;
const PREVIEW_HEIGHT = 250;
const THUMB_HEIGHT = 96;
const SPOT_NOTE_MS = 2500;

export default function CustomizeScreen() {
  const companions = useApiData(api.companions);
  const collection = useApiData(api.trinkets);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A locked skin / habitat being "tried on" in the preview (never equipped)
  const [tryingSkin, setTryingSkin] = useState<string | null>(null);
  const [tryingHabitat, setTryingHabitat] = useState<string | null>(null);
  const [hop, setHop] = useState(0);
  const [choosing, setChoosing] = useState<DisplaySpot | null>(null);
  const [spotNote, setSpotNote] = useState(false);
  const spotNoteTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (spotNoteTimer.current) clearTimeout(spotNoteTimer.current);
  }, []);

  const data = companions.data;
  const active = data?.active;
  const companion = data?.companions.find((c) => c.id === active?.companion_id);
  const habitats = data?.habitats ?? [];

  // Shared by skins and habitats: save, celebrate with a hop, refresh
  const save = async (action: () => Promise<unknown>) => {
    if (saving) return;
    setSaving(true);
    setError(null);
    try {
      await action();
      Haptics.selectionAsync();
      setHop((n) => n + 1);
      await companions.reloadQuietly();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  const wearSkin = (variant: CompanionVariant) => {
    if (!companion) return;
    setTryingSkin(null);
    save(() => api.setActiveCompanion({ companion_id: companion.id, variant_id: variant.id }));
  };
  const moveIn = (habitat: Habitat) => {
    if (!companion) return;
    setTryingHabitat(null);
    save(() => api.setHabitat(companion.id, habitat.id));
  };
  const rename = (name: string | null) => {
    if (!companion) return;
    save(() => api.renameCompanion(companion.id, name));
  };
  const doPrestige = () => {
    if (!companion) return;
    save(async () => {
      await api.prestige(companion.id);
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    });
  };
  const openSpot = (spot: DisplaySpot) => {
    Haptics.selectionAsync();
    setChoosing(spot);
  };
  const openTrinket = (trinket: Trinket) =>
    openSpot(companion?.display.left?.id === trinket.id ? 'left' : 'right');
  const showLockedSpot = () => {
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
    setSpotNote(true);
    if (spotNoteTimer.current) clearTimeout(spotNoteTimer.current);
    spotNoteTimer.current = setTimeout(() => setSpotNote(false), SPOT_NOTE_MS);
  };
  // Equip a trinket on a spot (null removes it). The sheet won't offer one that's
  // already on the other side.
  const setSpot = (spot: DisplaySpot, trinket: Trinket | null) => {
    if (!companion) return;
    const display = companion.display;
    const next = { right: display.right?.id ?? null, left: display.left?.id ?? null };
    next[spot] = trinket?.id ?? null;
    setChoosing(null);
    save(() => api.setDisplay(companion.id, next));
  };
  const refresh = () => {
    collection.reload();
    return companions.reload();
  };
  const toggleTry = (set: (fn: (id: string | null) => string | null) => void, id: string) => {
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
    set((current) => (current === id ? null : id));
  };

  const wearing = companion?.variants.find((v) => v.id === active?.variant_id);
  const trialSkin = companion?.variants.find((v) => v.id === tryingSkin);
  const home = habitats.find((h) => h.id === companion?.habitat) ?? FALLBACK_HABITAT;
  const trialHabitat = habitats.find((h) => h.id === tryingHabitat);

  return (
    <Screen nativeHeader refreshing={companions.refreshing} onRefresh={refresh}>
      <Stack.Screen options={{ title: '' }} />

      {companions.loading && <ActivityIndicator color={Colors.textSecondary} />}
      {(companions.error || error) && (
        <ThemedText type="small" themeColor="danger">
          {companions.error ?? error}
        </ThemedText>
      )}

      {companion && (
        <>
          <Preview
            companion={companion}
            variant={trialSkin ?? wearing}
            habitat={trialHabitat ?? home}
            hop={hop}
            onAddTrinket={openSpot}
            onTrinketPress={openTrinket}
            onLockedSpot={showLockedSpot}
            lockNote={
              trialSkin ? (
                <LockNote kind="bond" level={trialSkin.bond_level} />
              ) : trialHabitat ? (
                <LockNote kind="level" level={trialHabitat.unlock_level} />
              ) : spotNote ? (
                <PrestigeNote name={companion.name} />
              ) : null
            }
          />

          <TrinketSheet
            spot={choosing}
            companionName={companion.name}
            display={companion.display}
            trinkets={collection.data?.trinkets ?? []}
            onPick={setSpot}
            onTakeDown={(spot) => setSpot(spot, null)}
            onClose={() => setChoosing(null)}
          />

          {/* Kept short on purpose: what it wears and where it lives are marked in the Skins
              and Habitats sections */}
          <View style={styles.identity}>
            <NameEditor
              companion={companion}
              maxLength={data?.max_name_length ?? 16}
              busy={saving}
              onSave={rename}
            />
            <BondHearts bond={companion.bond} inline />
          </View>

          {companion.bond.xp_for_next_level === null && (
            <PrestigeCard companion={companion} busy={saving} onPrestige={doPrestige} />
          )}

          <TraitsSection companion={companion} companions={data?.companions ?? []} />

          <View style={styles.section}>
            <SectionHeader title="Skins" color={Colors.bond} />
            <ThemedText type="small" themeColor="textSecondary">
              Skins unlock with Bond. Tap a locked one to try it on.
            </ThemedText>
          </View>
          <View style={styles.grid}>
            {companion.variants.map((variant) => (
              <Swatch
                key={variant.id}
                companion={companion}
                variant={variant}
                equipped={variant.id === active?.variant_id}
                tryingOn={variant.id === tryingSkin}
                onPress={() =>
                  variant.unlocked ? wearSkin(variant) : toggleTry(setTryingSkin, variant.id)
                }
              />
            ))}
          </View>

          {habitats.length > 1 && (
            <>
              <View style={styles.section}>
                <SectionHeader title="Habitats" color={Colors.accent} />
                <ThemedText type="small" themeColor="textSecondary">
                  Habitats unlock as you level up. Tap a locked one to visit.
                </ThemedText>
              </View>
              <View style={styles.grid}>
                {habitats.map((habitat) => (
                  <HabitatCard
                    key={habitat.id}
                    habitat={habitat}
                    home={habitat.id === home.id}
                    visiting={habitat.id === tryingHabitat}
                    onPress={() =>
                      habitat.unlocked ? moveIn(habitat) : toggleTry(setTryingHabitat, habitat.id)
                    }
                  />
                ))}
              </View>
            </>
          )}

          <BondLog key={companion.id} companionId={companion.id} companionName={companion.name} />
        </>
      )}
    </Screen>
  );
}

function Preview({
  companion,
  variant,
  habitat,
  hop,
  onAddTrinket,
  onTrinketPress,
  onLockedSpot,
  lockNote,
}: {
  companion: CompanionData;
  variant?: CompanionVariant;
  habitat: Habitat;
  hop: number;
  onAddTrinket: (spot: DisplaySpot) => void;
  onTrinketPress: (trinket: Trinket) => void;
  onLockedSpot: () => void;
  lockNote: ReactNode;
}) {
  return (
    <View style={styles.window}>
      <HabitatSky habitat={habitat} />
      <HabitatStage
        habitat={habitat}
        height={PREVIEW_HEIGHT}
        display={companion.display}
        onTrinketPress={onTrinketPress}>
        <View style={styles.sprite}>
          <Companion companion={companion} variant={variant} celebrate={hop} />
        </View>
        <DisplaySlots
          display={companion.display}
          slots={companion.display_slots}
          stageHeight={PREVIEW_HEIGHT}
          onAdd={onAddTrinket}
          onLocked={onLockedSpot}
        />
      </HabitatStage>
      {lockNote && <View style={styles.lockNote}>{lockNote}</View>}
    </View>
  );
}

// What makes this companion different: its traits, locked ones included so there's
// something to aim for, with its best friend as the last row
function TraitsSection({
  companion,
  companions,
}: {
  companion: CompanionData;
  companions: CompanionData[];
}) {
  const traits = companion.traits;
  const hasFriend = bestFriendOf(companion, companions) !== null;
  if (!traits.length && !hasFriend) return null;
  const unlocked = traits.filter((t) => t.unlocked).length;
  const next = traits
    .filter((t) => !t.unlocked && t.prestige <= companion.bond.prestige)
    .sort((a, b) => a.min_bond - b.min_bond)[0];
  return (
    <>
      <View style={styles.section}>
        <SectionHeader
          title="Traits"
          color={Colors.bond}
          right={
            traits.length > 1 ? (
              <ThemedText type="small" themeColor="textMuted">
                {unlocked} of {traits.length}
              </ThemedText>
            ) : undefined
          }
        />
      </View>
      <Card style={styles.traits}>
        {traits.map((trait, i) => (
          <TraitRow
            key={trait.id}
            trait={trait}
            companion={companion}
            next={trait === next}
            divided={i > 0}
          />
        ))}
        <BestFriend
          companion={companion}
          companions={companions}
          style={[styles.trait, traits.length > 0 && styles.divided]}
        />
      </Card>
    </>
  );
}

// One trait: what it does and its value - or, locked, what unlocks it. The next one to
// unlock counts down in hearts; one behind a prestige stays a secret.
function TraitRow({
  trait,
  companion,
  next,
  divided,
}: {
  trait: Trait;
  companion: CompanionData;
  next: boolean;
  divided: boolean;
}) {
  const needsPrestige = !trait.unlocked && trait.prestige > companion.bond.prestige;
  const heartsToGo = trait.min_bond - companion.bond.best_level;
  const locked = !trait.unlocked;
  return (
    <View
      style={[styles.trait, divided && styles.divided]}
      accessible
      accessibilityLabel={
        needsPrestige
          ? `A hidden trait. Prestige ${companion.name} to reveal it.`
          : locked
            ? `${trait.name}, locked until Bond ${trait.min_bond}`
            : `${trait.name}: ${trait.description}, ${trait.value_label}`
      }>
      <View style={[styles.traitIcon, locked && (next ? styles.nextUp : styles.locked)]}>
        {needsPrestige ? <PixelStar scale={3} color={Colors.accent} /> : <PixelPerk scale={2} />}
      </View>
      <View style={[styles.grow, locked && styles.locked]}>
        <ThemedText type="smallBold">{needsPrestige ? '???' : trait.name}</ThemedText>
        {needsPrestige ? (
          <ThemedText type="small" themeColor="textSecondary">
            Prestige {companion.name} to reveal
          </ThemedText>
        ) : next && heartsToGo > 0 ? (
          <ThemedText type="small" themeColor="bond">
            {heartsToGo} {heartsToGo === 1 ? 'heart' : 'hearts'} to go
          </ThemedText>
        ) : (
          <ThemedText type="small" themeColor="textSecondary">
            {trait.description}
          </ThemedText>
        )}
      </View>
      {trait.unlocked ? (
        <ThemedText type="pixel" themeColor="bond">
          {trait.value_label}
        </ThemedText>
      ) : needsPrestige ? (
        <View style={styles.req}>
          <PixelStar scale={2} color={Colors.accent} />
          <ThemedText type="pixel" themeColor="accent">
            {trait.prestige}
          </ThemedText>
        </View>
      ) : (
        <View style={styles.req}>
          <PixelHeart fill={1} scale={2} />
          <ThemedText type="pixel" themeColor="bond">
            {trait.min_bond}
          </ThemedText>
        </View>
      )}
    </View>
  );
}

function PrestigeNote({ name }: { name: string }) {
  return (
    <>
      <PixelStar scale={2} color={Colors.accent} />
      <ThemedText type="small" themeColor="accent">
        Prestige {name} to unlock this spot
      </ThemedText>
    </>
  );
}

function LockNote({ kind, level }: { kind: 'bond' | 'level'; level: number }) {
  const color = kind === 'bond' ? 'bond' : 'accent';
  return (
    <>
      {kind === 'bond' && <PixelHeart fill={1} scale={2} />}
      <ThemedText type="small" themeColor={color}>
        Unlocks at {kind === 'bond' ? 'Bond' : 'LV'}{' '}
        <ThemedText type="pixel" themeColor={color}>
          {level}
        </ThemedText>
      </ThemedText>
    </>
  );
}

function Swatch({
  companion,
  variant,
  equipped,
  tryingOn,
  onPress,
}: {
  companion: CompanionData;
  variant: CompanionVariant;
  equipped: boolean;
  tryingOn: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      disabled={equipped}
      accessibilityRole="button"
      accessibilityState={{ selected: equipped }}
      accessibilityLabel={
        variant.unlocked
          ? `${variant.name}${equipped ? ', equipped' : ''}`
          : `${variant.name}, locked until Bond ${variant.bond_level}. Tap to try it on.`
      }
      style={({ pressed }) => [styles.third, pressed && styles.pressed]}>
      <Card style={[styles.swatch, equipped && styles.equipped, tryingOn && styles.tryingSkin]}>
        <View style={!variant.unlocked && styles.locked}>
          <Companion companion={companion} variant={variant} scale={SWATCH_SCALE} />
        </View>
        <ThemedText type="small" themeColor={equipped ? 'arc' : 'text'} numberOfLines={1}>
          {variant.name}
        </ThemedText>
        {equipped ? (
          <Tag label="Wearing" color={Colors.arc} style={styles.centered} />
        ) : !variant.unlocked ? (
          <View style={styles.req}>
            <PixelHeart fill={1} scale={2} />
            <ThemedText type="pixel" themeColor="bond">
              {variant.bond_level}
            </ThemedText>
          </View>
        ) : (
          <ThemedText type="small" themeColor="textMuted">
            Tap to wear
          </ThemedText>
        )}
      </Card>
    </Pressable>
  );
}

function HabitatCard({
  habitat,
  home,
  visiting,
  onPress,
}: {
  habitat: Habitat;
  home: boolean;
  visiting: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      disabled={home}
      accessibilityRole="button"
      accessibilityState={{ selected: home }}
      accessibilityLabel={
        habitat.unlocked
          ? `${habitat.name}${home ? ', current home' : ''}`
          : `${habitat.name}, unlocks at level ${habitat.unlock_level}. Tap to visit.`
      }
      style={({ pressed }) => [styles.half, pressed && styles.pressed]}>
      <Card style={[styles.habitatCard, home && styles.equipped, visiting && styles.visiting]}>
        <View style={[styles.thumb, !habitat.unlocked && styles.lockedThumb]}>
          <HabitatSky habitat={habitat} />
          <HabitatStage habitat={habitat} height={THUMB_HEIGHT} />
        </View>
        <View style={styles.habitatFooter}>
          <ThemedText type="small" themeColor={home ? 'arc' : 'text'} numberOfLines={1} style={styles.grow}>
            {habitat.name}
          </ThemedText>
          {home ? (
            <Tag label="Home" color={Colors.arc} />
          ) : !habitat.unlocked ? (
            <View style={styles.levelChip}>
              <ThemedText type="label" themeColor="accent" style={styles.levelChipLabel}>
                LV
              </ThemedText>
              <ThemedText type="pixel" themeColor="accent">
                {habitat.unlock_level}
              </ThemedText>
            </View>
          ) : null}
        </View>
      </Card>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  window: {
    height: PREVIEW_HEIGHT,
    borderRadius: Radius.xl,
    borderWidth: 1,
    borderColor: Colors.border,
    overflow: 'hidden',
  },
  sprite: { marginBottom: 18 },
  lockNote: {
    position: 'absolute',
    top: Spacing.three,
    alignSelf: 'center',
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.one + 2,
    paddingHorizontal: Spacing.three - 4,
    paddingVertical: Spacing.one + 1,
    borderRadius: Radius.pill,
    borderWidth: 1,
    borderColor: Colors.border,
    backgroundColor: 'rgba(25, 28, 43, 0.85)',
  },
  identity: { alignItems: 'center', gap: Spacing.two },
  traits: { gap: 0, paddingVertical: Spacing.one },
  trait: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
    paddingVertical: Spacing.two + 2,
  },
  traitIcon: { width: 32, alignItems: 'center' },
  divided: { borderTopWidth: 1, borderTopColor: Colors.border },
  section: { marginTop: Spacing.two, gap: Spacing.two },
  // Exact fractions: each cell carries its own padding as the gap (a fixed gap on
  // top of % widths overflows and wraps). The negative margin re-aligns the edges.
  grid: { flexDirection: 'row', flexWrap: 'wrap', marginHorizontal: -GRID_GAP / 2 },
  third: { width: '33.333%', padding: GRID_GAP / 2 },
  half: { width: '50%', padding: GRID_GAP / 2 },
  swatch: { alignItems: 'center', gap: Spacing.one + 2, padding: Spacing.two },
  equipped: { borderColor: Colors.arc, borderWidth: 2 },
  tryingSkin: { borderColor: Colors.bond, borderWidth: 2 },
  visiting: { borderColor: Colors.accent, borderWidth: 2 },
  locked: { opacity: 0.35 },
  nextUp: { opacity: 0.6 },
  centered: { alignSelf: 'center' },
  req: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
  habitatCard: { gap: Spacing.two, padding: Spacing.two },
  thumb: { height: THUMB_HEIGHT, borderRadius: Radius.md, overflow: 'hidden' },
  lockedThumb: { opacity: 0.45 },
  habitatFooter: { flexDirection: 'row', alignItems: 'center', gap: Spacing.two },
  grow: { flex: 1 },
  levelChip: {
    flexDirection: 'row',
    alignItems: 'baseline',
    gap: 3,
    paddingHorizontal: Spacing.two - 2,
    paddingVertical: 1,
    borderRadius: Radius.sm,
    borderWidth: 1,
    borderColor: `${Colors.accent}66`,
    backgroundColor: `${Colors.accent}14`,
  },
  levelChipLabel: { fontSize: 9, lineHeight: 12 },
  pressed: { opacity: 0.7 },
});
