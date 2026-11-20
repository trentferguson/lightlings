import type {
  Celebrations,
  CelebrationsAck,
  CompanionData,
  CompanionVariant,
  CompanionsResponse,
  SealIcon,
} from '@/lib/api';

// The overlay is only for the big moments: your level going up, a companion's Bond
// going up, and a seal completed. Everything else the backend reports (new completions,
// bounties ready) already shows on Home, so it's acknowledged quietly instead of
// interrupting.
export type CelebrationStep =
  | {
      kind: 'level';
      key: string;
      from: number;
      to: number;
      companion?: { data: CompanionData; variant?: CompanionVariant };
      unlocked: string[];
    }
  | {
      kind: 'bond';
      key: string;
      companionName: string;
      to: number;
      companion?: { data: CompanionData; variant?: CompanionVariant };
      newColors: string[];
    }
  | {
      kind: 'seal';
      key: string;
      name: string;
      title: string;
      color: string;
      icon: SealIcon;
    };

// Bond-ups first, then seals, building to the player level-up as the finale
export function buildSteps(c: Celebrations, companions: CompanionsResponse): CelebrationStep[] {
  const byId = (id: string) => companions.companions.find((x) => x.id === id);
  const steps: CelebrationStep[] = [];

  for (const up of c.bond_ups) {
    const data = byId(up.companion_id);
    const newColor = up.variants_unlocked[0];
    steps.push({
      kind: 'bond',
      key: `bond-${up.companion_id}`,
      companionName: up.companion_name,
      to: up.to_level,
      // Show it wearing the color it just unlocked
      companion: data && { data, variant: data.variants.find((v) => v.id === newColor?.id) },
      newColors: up.variants_unlocked.map((v) => v.name),
    });
  }

  for (const seal of c.seals_completed) {
    steps.push({
      kind: 'seal',
      key: `seal-${seal.id}`,
      name: seal.name,
      title: seal.title,
      color: seal.color,
      icon: seal.icon,
    });
  }

  if (c.level_up) {
    // A newly unlocked companion steals the show; otherwise your active one celebrates
    const newcomer = c.companions_unlocked[0] && byId(c.companions_unlocked[0].id);
    const activeData = companions.active ? byId(companions.active.companion_id) : undefined;
    const companion = newcomer
      ? { data: newcomer }
      : activeData && {
          data: activeData,
          variant: activeData.variants.find((v) => v.id === companions.active?.variant_id),
        };
    steps.push({
      kind: 'level',
      key: 'level',
      from: c.level_up.from_level,
      to: c.level_up.to_level,
      companion,
      unlocked: c.companions_unlocked.map((u) => u.name),
    });
  }

  return steps;
}

// Acknowledge everything pending - including the completions and bounties the
// overlay no longer shows - so none of it lingers or replays later
export function ackFor(c: Celebrations): CelebrationsAck {
  return {
    goal_ids: c.completions.map((item) => item.goal_id),
    level: c.level_up?.to_level ?? null,
    bond_levels: Object.fromEntries(c.bond_ups.map((b) => [b.companion_id, b.to_level])),
    bounty_ids: c.bounties_ready.map((b) => b.id),
    week_start: c.week_start,
    seal_ids: c.seals_completed.map((s) => s.id),
  };
}

// Anything pending at all (shown or not) - worth a quiet ack
export function hasPending(c: Celebrations): boolean {
  return (
    c.completions.length > 0 ||
    c.bounties_ready.length > 0 ||
    c.bond_ups.length > 0 ||
    c.level_up !== null ||
    c.companions_unlocked.length > 0 ||
    c.seals_completed.length > 0
  );
}
