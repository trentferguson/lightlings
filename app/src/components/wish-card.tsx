// The companion's current wish, under its card on Home. Deliberately not styled like the
// other cards: bounties are jobs from the world, a wish is the companion talking. So
// it's a pixel RPG text box - stepped corners, a nameplate, the line in the pixel font -
// with a thought trail rising toward the companion, the Bond reward as a badge on the
// opposite corner, and today's wishes as a growing constellation beside the text. The
// line is set like RPG dialogue (a small lead-in, then the ask with its key words in
// lilac) and typed out when the wish is new. Once a wish comes true the whole card is
// the grant button; after the daily limit it says thanks and counts down to the reset.
import { Fragment, useEffect, useState, type ReactNode } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from 'react-native';
import Animated, { FadeInDown, useReducedMotion } from 'react-native-reanimated';

import { NightSky } from '@/components/night-sky';
import { ThemedText } from '@/components/themed-text';
import { WishConstellation } from '@/components/wish-constellation';
import { PixelBox } from '@/components/ui/pixel-box';
import { PixelHeart } from '@/components/ui/pixel-heart';
import { PixelStar } from '@/components/ui/pixel-star';
import { Colors, Fonts, Spacing } from '@/constants/theme';
import type { CompanionData, WishPart, WishState } from '@/lib/api';
import { timeUntil } from '@/lib/format';

// PixelBox cuts its corners by painting over them, so these must be opaque.
// BORDER is the void purple at ~50% over the page background.
const BORDER = '#73588E';
const INNER = '#17132A';
const READY = { border: Colors.void, inner: '#1F1838' };
const REWARD = {
  border: '#9A587A',
  borderReady: Colors.bond,
  fill: '#33213A',
  fillReady: '#45284A',
};
const STEP = 3;
const STARLIGHT = '#F3E2FF';
const QUOTE = '#F1ECFF';
const DONE_TEXT = "That's every wish for today. Thank you for all of them!";
// Typewriter speed, per letter (~1.5s for the longest wish)
const TYPE_MS = 28;
// Wishes already typed out this session, so coming back to Home doesn't replay them
const typedThisSession = new Set<string>();

type Props = {
  state: WishState;
  companion: CompanionData;
  granting: boolean;
  onGrant: () => void;
};

export function WishCard({ state, companion, granting, onGrant }: Props) {
  const wish = state.wish;
  // Every wish for today granted - the companion is content until the reset
  const done = !wish && state.daily_limit > 0 && state.granted_today >= state.daily_limit;
  if (!wish && !done) return null;
  const ready = !!wish?.complete;
  const border = ready ? READY.border : BORDER;
  const inner = ready ? READY.inner : INNER;
  const text = wish ? wish.text : DONE_TEXT;
  // Older servers send only the plain line - show it whole, unhighlighted
  const parts: WishPart[] = wish?.parts?.length ? wish.parts : [{ text, highlight: false }];
  const lead = wish?.parts?.length ? (wish.lead ?? null) : null;

  return (
    <Pressable
      onPress={onGrant}
      disabled={!ready || granting}
      accessible={ready}
      accessibilityRole={ready ? 'button' : undefined}
      accessibilityLabel={ready ? `Grant wish: ${text}` : undefined}
      accessibilityState={{ busy: granting }}
      style={({ pressed }) => [styles.wrap, (pressed || granting) && styles.pressed]}>
      <View pointerEvents="none" style={styles.trail}>
        <View style={[styles.trailSmall, ready && styles.trailReady]} />
        <View style={[styles.trailLarge, ready && styles.trailReady]} />
      </View>

      <PixelBox
        fill={border}
        cut={Colors.background}
        step={STEP}
        style={[styles.frame, ready && styles.glow]}>
        <PixelBox fill={inner} cut={border} step={STEP} style={styles.inner}>
          <NightSky bright={ready} />
          <View style={styles.body}>
            {/* Keyed by its place in the chain, so each new wish drifts in while the
                constellation stays put */}
            <Animated.View
              key={state.granted_today}
              entering={FadeInDown.duration(320)}
              style={styles.speech}>
              <WishSpeech
                typeKey={wish ? `${wish.id}@${wish.made_at}` : `done@${state.day_end}`}
                lead={lead}
                parts={parts}
                footer={
                  ready ? (
                    granting ? (
                      <ActivityIndicator size="small" color={STARLIGHT} style={styles.spinner} />
                    ) : (
                      <View style={styles.hint}>
                        <PixelStar scale={1} color={STARLIGHT} glint={false} />
                        <ThemedText style={styles.hintText}>Tap to grant</ThemedText>
                      </View>
                    )
                  ) : done ? (
                    <ThemedText type="pixel" style={styles.resets}>
                      New wishes in {timeUntil(state.day_end)}
                    </ThemedText>
                  ) : null
                }
              />
            </Animated.View>

            <WishConstellation
              granted={state.granted_today}
              limit={state.daily_limit}
              ready={ready}
              // No wish needs more than one run today, but the format allows it
              note={wish && wish.count > 1 && !ready ? `${wish.progress}/${wish.count}` : undefined}
            />
          </View>
        </PixelBox>
      </PixelBox>

      <PixelBox
        fill={Colors.void}
        cut={Colors.background}
        cutBottom={inner}
        step={2}
        style={styles.nameplate}>
        <PixelStar scale={1} color={Colors.onVoid} glint={false} />
        <ThemedText style={styles.name}>
          {done ? 'All wishes granted' : ready ? 'Wish came true!' : `${companion.name} wishes`}
        </ThemedText>
      </PixelBox>

      {wish && (
        <PixelBox
          fill={ready ? REWARD.borderReady : REWARD.border}
          cut={Colors.background}
          cutBottom={inner}
          step={2}
          style={styles.rewardFrame}>
          <PixelBox
            fill={ready ? REWARD.fillReady : REWARD.fill}
            cut={ready ? REWARD.borderReady : REWARD.border}
            step={2}
            style={styles.reward}>
            <PixelHeart fill={1} scale={2} />
            <ThemedText type="pixel" themeColor="bond" style={styles.rewardText}>
              +{wish.bond_xp}
            </ThemedText>
          </PixelBox>
        </PixelBox>
      )}
    </Pressable>
  );
}

// The wish line, RPG-dialogue style: the lead-in small and dim on its own line, the ask
// below with its key words highlighted. A new wish types out a letter at a time (once
// per wish per session, never with Reduce Motion). The letters still to come are laid
// out but transparent, so the lines wrap where they'll end up and the card doesn't
// grow as it types. The footer waits for the line to finish.
function WishSpeech({
  typeKey,
  lead,
  parts,
  footer,
}: {
  typeKey: string;
  lead: string | null;
  parts: WishPart[];
  footer: ReactNode;
}) {
  const reduceMotion = useReducedMotion();
  const leadText = lead ? `${lead}...` : '';
  const total = leadText.length + parts.reduce((n, p) => n + p.text.length, 0);
  const instant = reduceMotion || typedThisSession.has(typeKey);
  const [shown, setShown] = useState(instant ? total : 0);

  // Runs once: the card remounts this (keyed by its place in the chain) per wish
  useEffect(() => {
    if (instant) return;
    let n = 0;
    const id = setInterval(() => {
      n += 1;
      setShown(n);
      if (n >= total) {
        clearInterval(id);
        typedThisSession.add(typeKey);
      }
    }, TYPE_MS);
    return () => clearInterval(id);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  let offset = 0;
  const reveal = (text: string) => {
    const n = Math.max(0, Math.min(text.length, shown - offset));
    offset += text.length;
    return [text.slice(0, n), text.slice(n)] as const;
  };
  const [leadShown, leadRest] = reveal(leadText);

  return (
    <>
      {lead && (
        <ThemedText style={styles.lead}>
          {leadShown}
          <Text style={styles.unrevealed}>{leadRest}</Text>
        </ThemedText>
      )}
      {/* Plain Text inside, so the spans inherit the quote's font */}
      <ThemedText style={styles.quote}>
        {parts.map((part, i) => {
          const [typed, rest] = reveal(part.text);
          return (
            <Fragment key={i}>
              <Text style={part.highlight && styles.highlight}>{typed}</Text>
              <Text style={styles.unrevealed}>{rest}</Text>
            </Fragment>
          );
        })}
      </ThemedText>
      {footer && <View style={shown < total && styles.unrevealed}>{footer}</View>}
    </>
  );
}

const styles = StyleSheet.create({
  wrap: { marginTop: Spacing.one },
  pressed: { opacity: 0.8, transform: [{ scale: 0.98 }] },
  trail: {
    position: 'absolute',
    top: -17,
    left: 0,
    right: 0,
    alignItems: 'center',
    gap: 2,
  },
  trailSmall: {
    width: 4,
    height: 4,
    marginLeft: -12,
    backgroundColor: `${Colors.void}73`,
  },
  trailLarge: { width: 7, height: 7, backgroundColor: `${Colors.void}99` },
  trailReady: { backgroundColor: Colors.void },
  frame: { padding: STEP },
  glow: {
    shadowColor: Colors.void,
    shadowOpacity: 0.4,
    shadowRadius: 12,
    shadowOffset: { width: 0, height: 0 },
  },
  inner: {
    paddingTop: Spacing.four - 4,
    paddingHorizontal: Spacing.three,
    paddingBottom: Spacing.two + 4,
  },
  body: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.three - 4,
  },
  speech: { flex: 1, gap: Spacing.one },
  // "I wish we could..." - the same every time, so it steps back
  lead: {
    fontFamily: Fonts.pixel,
    fontSize: 15,
    lineHeight: 18,
    color: `${QUOTE}8C`,
  },
  quote: {
    fontFamily: Fonts.pixel,
    fontSize: 19,
    lineHeight: 24,
    color: QUOTE,
  },
  highlight: { color: Colors.void },
  // Not typed yet: laid out (so lines wrap where they'll end up) but invisible
  unrevealed: { color: 'transparent', opacity: 0 },
  hint: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  hintText: {
    fontFamily: Fonts.pixel,
    fontSize: 15,
    lineHeight: 18,
    color: STARLIGHT,
  },
  spinner: { alignSelf: 'flex-start', height: 18 },
  rewardFrame: { position: 'absolute', top: -11, right: 14, padding: 2 },
  reward: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: Spacing.one + 1,
    paddingVertical: 2,
    paddingHorizontal: 8,
  },
  rewardText: { fontSize: 17, lineHeight: 18 },
  nameplate: {
    position: 'absolute',
    top: -11,
    left: 14,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    paddingTop: 4,
    paddingBottom: 3,
    paddingHorizontal: 10,
  },
  name: {
    fontFamily: Fonts.pixel,
    fontSize: 14,
    lineHeight: 16,
    letterSpacing: 0.6,
    textTransform: 'uppercase',
    color: Colors.onVoid,
  },
  resets: {
    fontSize: 15,
    lineHeight: 18,
    color: `${Colors.void}B3`,
  },
});
