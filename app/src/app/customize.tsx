// The active companion's dressing room: preview it, pick its skin, habitat and aura, set
// out the trinkets it shows off, and see how its Bond is growing. Skins unlock by Bond
// (some by prestige or a seal), habitats by player level, auras account-wide by whatever
// auras.yaml says; locked ones can be tried on in the preview. Auras are picked in a sheet
// (aura-sheet.tsx) from a row between Skins and Habitats; opening it scrolls the preview
// back into view above the sheet. Trinkets go on
// right in the preview: tap a "+" beside the companion (or a trinket already there) to
// pick from your shelf. At max Bond it can be prestiged here. (Choosing *which*
// companion is the picker sheet on Home - companion-sheet.tsx.)
import * as Haptics from '@/lib/haptics';
import { Stack } from 'expo-router';
import { type ComponentRef, type ReactNode, useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from 'react-native';
import { useReducedMotion } from 'react-native-reanimated';

import { AuraSheet, AuraSwatch, ROW_FPS, useAuraGeometry } from '@/components/aura-sheet';
import { BondHearts } from '@/components/bond-hearts';
import { BondLog } from '@/components/bond-log';
import { Companion, useClock } from '@/components/companion';
import { DisplaySlots } from '@/components/display-slots';
import { BestFriend, bestFriendOf } from '@/components/friendship';
import { NameEditor } from '@/components/name-editor';
import { FALLBACK_HABITAT, HabitatSky, HabitatStage } from '@/components/habitat-scene';
import { PrestigeCard } from '@/components/prestige-card';
import { ThemedText } from '@/components/themed-text';
import { TrinketSheet } from '@/components/trinket-sheet';
import { Card } from '@/components/ui/card';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { isPixelIcon, PixelIcon } from '@/components/ui/pixel-icon';
import { PixelPerk } from '@/components/ui/pixel-perk';
import { PixelStar } from '@/components/ui/pixel-star';
import { Screen } from '@/components/ui/screen';
import { SectionHeader } from '@/components/ui/section-header';
import { Tag } from '@/components/ui/tag';
import { Colors, Radius, Spacing } from '@/constants/theme';
import { useApiData } from '@/hooks/use-api-data';
import {
  api,
  type Aura,
  type CompanionData,
  type CompanionsResponse,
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

// One companion changed in the list, for showing a change before the server confirms it
function withCompanion(id: string, change: (c: CompanionData) => CompanionData) {
  return (data: CompanionsResponse): CompanionsResponse => ({
    ...data,
    companions: data.companions.map((c) => (c.id === id ? change(c) : c)),
  });
}

export default function CustomizeScreen() {
  const companions = useApiData(api.companions);
  const collection = useApiData(api.trinkets);
  const [prestiging, setPrestiging] = useState(false);
  const saves = useRef<Promise<void>>(Promise.resolve());
  const [error, setError] = useState<string | null>(null);
  // A locked skin / habitat being "tried on" in the preview (never equipped)
  const [tryingSkin, setTryingSkin] = useState<string | null>(null);
  const [tryingHabitat, setTryingHabitat] = useState<string | null>(null);
  const [tryingAura, setTryingAura] = useState<string | null>(null);
  const [hop, setHop] = useState(0);
  const [choosing, setChoosing] = useState<DisplaySpot | null>(null);
  const [pickingAura, setPickingAura] = useState(false);
  const scrollRef = useRef<ComponentRef<typeof ScrollView>>(null);
  const scrollY = useRef<number | null>(null);
  const previewRef = useRef<ComponentRef<typeof View>>(null);
  // Where the preview sits on screen before any scrolling
  const previewRestTop = useRef<number | null>(null);
  const [spotNote, setSpotNote] = useState(false);
  const spotNoteTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (spotNoteTimer.current) clearTimeout(spotNoteTimer.current);
  }, []);

  const data = companions.data;
  const active = data?.active;
  const companion = data?.companions.find((c) => c.id === active?.companion_id);
  const habitats = data?.habitats ?? [];
  const auras = data?.auras ?? [];

  // Skins, habitats, names and trinkets: the change shows (with a hop) the moment you tap,
  // and saves behind it. Saves run one at a time in tap order; once the last one lands the
  // screen reloads, which also puts things right if one failed (its error shows).
  const save = (
    apply: (data: CompanionsResponse) => CompanionsResponse,
    action: () => Promise<unknown>,
  ) => {
    setError(null);
    companions.mutate(apply);
    Haptics.selectionAsync();
    setHop((n) => n + 1);
    const run = saves.current.then(action).then(
      () => {},
      (e: unknown) => setError(e instanceof Error ? e.message : String(e)),
    );
    saves.current = run;
    run.then(() => {
      if (saves.current === run) companions.reloadQuietly();
    });
  };

  const wearSkin = (variant: CompanionVariant) => {
    if (!companion) return;
    setTryingSkin(null);
    save(
      (d) => ({
        ...withCompanion(companion.id, (c) => ({ ...c, look: variant.id }))(d),
        active: { companion_id: companion.id, variant_id: variant.id },
      }),
      () => api.setActiveCompanion({ companion_id: companion.id, variant_id: variant.id }),
    );
  };
  const moveIn = (habitat: Habitat) => {
    if (!companion) return;
    setTryingHabitat(null);
    save(
      withCompanion(companion.id, (c) => ({ ...c, habitat: habitat.id })),
      () => api.setHabitat(companion.id, habitat.id),
    );
  };
  // null takes it off
  const wearAura = (aura: Aura | null) => {
    if (!companion) return;
    setTryingAura(null);
    save(
      withCompanion(companion.id, (c) => ({ ...c, aura: aura?.id ?? null })),
      () => api.setAura(companion.id, aura?.id ?? null),
    );
  };
  const rename = (name: string | null) => {
    if (!companion) return;
    save(
      // Blank goes back to the species; the server trims and checks it, and the reload
      // after the save shows exactly what it kept
      withCompanion(companion.id, (c) => ({ ...c, name: name?.trim() || c.species })),
      () => api.renameCompanion(companion.id, name),
    );
  };
  // The one change that waits for the server: it works out the new Bond, and it's a moment
  const doPrestige = async () => {
    if (!companion || prestiging) return;
    setPrestiging(true);
    setError(null);
    try {
      await api.prestige(companion.id);
      Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      setHop((n) => n + 1);
      await companions.reloadQuietly();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setPrestiging(false);
    }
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
    save(
      withCompanion(companion.id, (c) => ({ ...c, display: { ...c.display, [spot]: trinket } })),
      () => api.setDisplay(companion.id, next),
    );
  };
  const refresh = () => {
    collection.reload();
    return companions.reload();
  };
  // The aura sheet covers the bottom half and tries auras on in the preview, so opening it
  // scrolls back until the preview is where it sat when the page loaded
  const openAuras = () => {
    Haptics.selectionAsync();
    setTryingAura(null);
    setPickingAura(true);
    const y = scrollY.current;
    const rest = previewRestTop.current;
    if (y === null || rest === null) return;
    previewRef.current?.measureInWindow((_x, top) => {
      if (top < rest - 1) scrollRef.current?.scrollTo({ y: y - (rest - top), animated: true });
    });
  };
  const toggleTry = (set: (fn: (id: string | null) => string | null) => void, id: string) => {
    Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light);
    set((current) => (current === id ? null : id));
  };

  const wearing = companion?.variants.find((v) => v.id === active?.variant_id);
  const trialSkin = companion?.variants.find((v) => v.id === tryingSkin);
  const home = habitats.find((h) => h.id === companion?.habitat) ?? FALLBACK_HABITAT;
  const trialHabitat = habitats.find((h) => h.id === tryingHabitat);
  const wornAura = auras.find((a) => a.id === companion?.aura) ?? null;
  const trialAura = auras.find((a) => a.id === tryingAura);

  return (
    <Screen
      nativeHeader
      refreshing={companions.refreshing}
      onRefresh={refresh}
      scrollRef={scrollRef}
      onScrollY={(y) => {
        scrollY.current = y;
      }}>
      <Stack.Screen options={{ title: '' }} />

      {companions.loading && <ActivityIndicator color={Colors.textSecondary} />}
      {(companions.error || error) && (
        <ThemedText type="small" themeColor="danger">
          {companions.error ?? error}
        </ThemedText>
      )}

      {companion && (
        <>
          <View
            ref={previewRef}
            collapsable={false}
            onLayout={() => {
              if (previewRestTop.current !== null || scrollY.current !== null) return;
              previewRef.current?.measureInWindow((_x, top) => {
                previewRestTop.current = top;
              });
            }}>
            <Preview
              companion={companion}
              variant={trialSkin ?? wearing}
              habitat={trialHabitat ?? home}
              aura={trialAura ?? wornAura}
              hop={hop}
              onAddTrinket={openSpot}
              onTrinketPress={openTrinket}
              onLockedSpot={showLockedSpot}
              lockNote={
                trialSkin ? (
                  needsMoreThanBond(trialSkin) ? (
                    <RuleNote label={trialSkin.unlock_label} />
                  ) : (
                    <LockNote kind="bond" level={trialSkin.bond_level} />
                  )
                ) : trialHabitat ? (
                  <LockNote kind="level" level={trialHabitat.unlock_level} />
                ) : trialAura ? (
                  <RuleNote label={trialAura.unlock_label} />
                ) : spotNote ? (
                  <PrestigeNote name={companion.name} />
                ) : null
              }
            />
          </View>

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
              busy={false}
              onSave={rename}
            />
            <BondHearts bond={companion.bond} inline />
          </View>

          {companion.bond.xp_for_next_level === null && (
            <PrestigeCard companion={companion} busy={prestiging} onPrestige={doPrestige} />
          )}

          <TraitsSection companion={companion} companions={data?.companions ?? []} />

          <View style={styles.section}>
            <SectionHeader plain title="Skins" />
            <ThemedText type="small" themeColor="textSecondary" style={styles.caption}>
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

          {auras.length > 0 && (
            <View style={styles.section}>
              <AuraRow
                companion={companion}
                worn={wornAura}
                unlocked={auras.filter((a) => a.unlocked).length}
                total={auras.length}
                onPress={openAuras}
              />
              <AuraSheet
                visible={pickingAura}
                companion={companion}
                auras={auras}
                wornId={wornAura?.id ?? null}
                tryingId={tryingAura}
                onWear={wearAura}
                onTry={setTryingAura}
                onClose={() => {
                  setPickingAura(false);
                  setTryingAura(null);
                }}
              />
            </View>
          )}

          {habitats.length > 1 && (
            <>
              <View style={styles.section}>
                <SectionHeader plain title="Habitats" />
                <ThemedText type="small" themeColor="textSecondary" style={styles.caption}>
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
  aura,
  hop,
  onAddTrinket,
  onTrinketPress,
  onLockedSpot,
  lockNote,
}: {
  companion: CompanionData;
  variant?: CompanionVariant;
  habitat: Habitat;
  aura: Aura | null;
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
          <Companion companion={companion} variant={variant} aura={aura} celebrate={hop} />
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

// What makes this companion different: its signature trait up top, then the rest (locked
// ones included, so there's something to aim for) with its best friend as the last row
function TraitsSection({
  companion,
  companions,
}: {
  companion: CompanionData;
  companions: CompanionData[];
}) {
  const traits = companion.traits;
  const [signature, ...rest] = traits;
  const hasFriend = bestFriendOf(companion, companions) !== null;
  if (!signature && !hasFriend) return null;
  const unlocked = traits.filter((t) => t.unlocked).length;
  const next = rest
    .filter((t) => !t.unlocked && t.prestige <= companion.bond.prestige)
    .sort((a, b) => a.min_bond - b.min_bond)[0];
  return (
    <>
      <View style={styles.section}>
        <SectionHeader
          plain
          title="Traits"
          right={
            traits.length > 1 ? (
              <ThemedText type="small" themeColor="textMuted">
                {unlocked} of {traits.length}
              </ThemedText>
            ) : undefined
          }
        />
      </View>
      {signature && <SignatureTrait trait={signature} />}
      {(rest.length > 0 || hasFriend) && (
        <Card style={styles.traits}>
          {rest.map((trait, i) => (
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
            style={[styles.trait, rest.length > 0 && styles.divided]}
          />
        </Card>
      )}
    </>
  );
}

// Its first trait - always unlocked - with the companion's own icon
function SignatureTrait({ trait }: { trait: Trait }) {
  return (
    <Card
      style={styles.signature}
      accessible
      accessibilityLabel={`Signature trait, ${trait.name}: ${trait.description}, ${trait.value_label} Bond`}>
      <View style={styles.signatureTile}>
        {trait.icon && isPixelIcon(trait.icon) ? (
          <PixelIcon name={trait.icon} scale={3} color={Colors.arc} />
        ) : (
          <PixelPerk scale={3} color={Colors.arc} />
        )}
      </View>
      <View style={styles.signatureText}>
        <View style={styles.signatureTop}>
          <ThemedText type="label" themeColor="bond">
            Signature
          </ThemedText>
          <BondPill value={trait.value_label} withUnit />
        </View>
        <ThemedText type="heading">{trait.name}</ThemedText>
        <ThemedText type="small" themeColor="textSecondary">
          {trait.description}
        </ThemedText>
      </View>
    </Card>
  );
}

// "×1.2 Bond" - a trait multiplies Bond, never player XP
function BondPill({ value, withUnit = false }: { value: string; withUnit?: boolean }) {
  return (
    <View style={styles.pill}>
      <ThemedText type="pixel" themeColor="bond" style={styles.pillValue}>
        {value}
      </ThemedText>
      {withUnit && (
        <ThemedText type="smallBold" themeColor="bond" style={styles.pillUnit}>
          Bond
        </ThemedText>
      )}
    </View>
  );
}

// One trait after the signature: what it does and its value - or, locked, what unlocks
// it. The next one to unlock shows how close it is; one behind a prestige stays a secret.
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
  const best = companion.bond.best_level;
  const heartsToGo = trait.min_bond - best;
  const locked = !trait.unlocked;
  const showProgress = next && heartsToGo > 0;
  return (
    <View
      style={[styles.trait, divided && styles.divided]}
      accessible
      accessibilityLabel={
        needsPrestige
          ? `A hidden trait. Prestige ${companion.name} to reveal it.`
          : locked
            ? `${trait.name}: ${trait.description}. Unlocks at Bond ${trait.min_bond}, ${heartsToGo} to go`
            : `${trait.name}: ${trait.description}, ${trait.value_label} Bond`
      }>
      <View style={[styles.traitTile, locked && styles.traitTileLocked]}>
        {needsPrestige ? (
          <PixelStar scale={3} color={Colors.accent} />
        ) : (
          <View style={locked && styles.locked}>
            <PixelPerk scale={2} color={locked ? Colors.textMuted : Colors.arc} />
          </View>
        )}
      </View>
      <View style={[styles.grow, locked && !next && styles.nextUp]}>
        <ThemedText type="smallBold" themeColor={locked ? 'textSecondary' : 'text'}>
          {needsPrestige ? '???' : trait.name}
        </ThemedText>
        <ThemedText
          type="small"
          themeColor={locked ? 'textMuted' : 'textSecondary'}
          style={styles.traitDescription}>
          {needsPrestige ? `Prestige ${companion.name} to reveal` : trait.description}
        </ThemedText>
      </View>
      {trait.unlocked ? (
        <BondPill value={trait.value_label} />
      ) : needsPrestige ? (
        <View style={styles.req}>
          <PixelStar scale={2} color={Colors.accent} />
          <ThemedText type="pixel" themeColor="accent">
            {trait.prestige}
          </ThemedText>
        </View>
      ) : (
        // The heart and level say where it unlocks; the bar under them, how close it is
        <View style={styles.reqStack}>
          <View style={styles.req}>
            <PixelHeart fill={1} scale={2} />
            <ThemedText type="pixel" themeColor="bond">
              {trait.min_bond}
            </ThemedText>
          </View>
          {showProgress && (
            <View style={styles.progressTrack}>
              <View
                style={[
                  styles.progressFill,
                  { width: `${Math.min(100, (best / trait.min_bond) * 100)}%` },
                ]}
              />
            </View>
          )}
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

// A skin that also needs a prestige or a seal (older servers send neither)
function needsMoreThanBond(variant: CompanionVariant) {
  return !!variant.prestige || !!variant.seal;
}

// For locks that aren't a single number: "Prestige 1", "Lone Wolf seal"
function RuleNote({ label }: { label: string | null }) {
  return (
    <>
      <PixelStar scale={2} color={Colors.accent} />
      <ThemedText type="small" themeColor="accent">
        {label ? `Unlocks with ${label}` : 'Locked'}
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
          : `${variant.name}, locked until ${variant.unlock_label ?? `Bond ${variant.bond_level}`}. Tap to try it on.`
      }
      style={({ pressed }) => [styles.third, pressed && styles.pressed]}>
      <Card style={[styles.swatch, equipped && styles.equipped, tryingOn && styles.tryingSkin]}>
        <View style={!variant.unlocked && styles.locked}>
          <Companion companion={companion} variant={variant} scale={SWATCH_SCALE} still />
        </View>
        <ThemedText type="small" themeColor={equipped ? 'arc' : 'text'} numberOfLines={1}>
          {variant.name}
        </ThemedText>
        {equipped ? (
          <Tag label="Wearing" color={Colors.arc} style={styles.centered} />
        ) : !variant.unlocked && needsMoreThanBond(variant) ? (
          <ThemedText type="small" themeColor="accent" numberOfLines={2} style={styles.centeredText}>
            {variant.unlock_label}
          </ThemedText>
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

// Opens the aura sheet: what it's wearing, and how many you've earned
function AuraRow({
  companion,
  worn,
  unlocked,
  total,
  onPress,
}: {
  companion: CompanionData;
  worn: Aura | null;
  unlocked: number;
  total: number;
  onPress: () => void;
}) {
  const geometry = useAuraGeometry(companion);
  const reduceMotion = useReducedMotion();
  const t = useClock(!!worn && !reduceMotion, ROW_FPS);
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityLabel={`Aura: ${worn?.name ?? 'none'}. ${unlocked} of ${total} unlocked. Opens the aura picker.`}
      style={({ pressed }) => pressed && styles.pressed}>
      <Card style={styles.auraRow}>
        <View style={styles.auraIcon}>
          {worn ? (
            <AuraSwatch t={t} geometry={geometry} aura={worn} scale={0.5} />
          ) : (
            <View style={styles.auraNone} />
          )}
        </View>
        <View style={styles.grow}>
          <ThemedText type="small" themeColor="textSecondary">
            Aura
          </ThemedText>
          <ThemedText numberOfLines={1}>{worn?.name ?? 'None'}</ThemedText>
        </View>
        <ThemedText type="small" themeColor="textMuted">
          {unlocked}/{total} unlocked
        </ThemedText>
        <ThemedText themeColor="textSecondary" style={styles.chevron}>
          ›
        </ThemedText>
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

// Trait icon tiles - BestFriend's portrait slot under them is the same width
const TRAIT_TILE = 40;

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
    paddingVertical: Spacing.two + 1,
  },
  // A notch under the signature card's, so the secondary rows stay compact
  traitDescription: { fontSize: 13, lineHeight: 18 },
  traitTile: {
    width: TRAIT_TILE,
    height: TRAIT_TILE,
    borderRadius: Radius.sm + 2,
    backgroundColor: `${Colors.arc}1F`,
    alignItems: 'center',
    justifyContent: 'center',
  },
  traitTileLocked: {
    backgroundColor: 'rgba(236, 234, 244, 0.05)',
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: 'rgba(236, 234, 244, 0.16)',
  },
  signature: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: Spacing.three - 2,
    borderColor: `${Colors.bond}52`,
  },
  signatureTile: {
    width: 52,
    height: 52,
    borderRadius: Radius.md,
    backgroundColor: `${Colors.arc}1F`,
    alignItems: 'center',
    justifyContent: 'center',
  },
  signatureText: { flex: 1, gap: 2 },
  signatureTop: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: Spacing.two,
  },
  pill: {
    flexDirection: 'row',
    alignItems: 'baseline',
    gap: Spacing.one,
    paddingHorizontal: Spacing.two + 1,
    paddingVertical: 1,
    borderRadius: Radius.pill,
    borderWidth: 1,
    borderColor: `${Colors.bond}59`,
    backgroundColor: `${Colors.bond}1F`,
  },
  pillValue: { lineHeight: 20 },
  pillUnit: { fontSize: 12, lineHeight: 16 },
  reqStack: { alignItems: 'flex-end', gap: Spacing.one + 1 },
  progressTrack: {
    width: 44,
    height: 5,
    borderRadius: Radius.pill,
    backgroundColor: Colors.backgroundSelected,
    overflow: 'hidden',
  },
  progressFill: { height: '100%', borderRadius: Radius.pill, backgroundColor: Colors.bond },
  divided: { borderTopWidth: 1, borderTopColor: Colors.border },
  section: { marginTop: Spacing.two, gap: Spacing.two },
  // Lines up with a plain SectionHeader's inset
  caption: { paddingHorizontal: Spacing.one },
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
  centeredText: { textAlign: 'center' },
  req: { flexDirection: 'row', alignItems: 'center', gap: Spacing.one + 2 },
  habitatCard: { gap: Spacing.two, padding: Spacing.two },
  auraRow: { flexDirection: 'row', alignItems: 'center', gap: Spacing.three - 4, padding: Spacing.two },
  auraIcon: {
    width: 48,
    height: 48,
    borderRadius: Radius.md,
    backgroundColor: Colors.backgroundSelected,
    alignItems: 'center',
    justifyContent: 'center',
    overflow: 'hidden',
  },
  auraNone: {
    width: 22,
    height: 22,
    borderRadius: 11,
    borderWidth: 1,
    borderStyle: 'dashed',
    borderColor: 'rgba(236, 234, 244, 0.25)',
  },
  chevron: { fontSize: 22, lineHeight: 24 },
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
