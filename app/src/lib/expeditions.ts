import { Colors } from '@/constants/theme';
import type { CompanionData, CompanionsResponse, ExpeditionOffer } from '@/lib/api';

// Each destination type wears its own color (sky, trail, icon, difficulty pips) so the
// board reads at a glance. Green matches the Uncommon rarity.
const KIND_COLORS: Record<string, string> = {
  lost_sector: Colors.arc,
  mission: '#7BC866',
  exotic_mission: Colors.accent,
  dungeon: Colors.void,
};

export function kindColor(kind: string): string {
  return KIND_COLORS[kind] ?? Colors.textSecondary;
}

// "Falcon", "Falcon and Engram", "Crow, Falcon and Engram"
export function joinNames(names: string[]): string {
  if (names.length < 2) return names.join('');
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}

export function isAway(companion: CompanionData, now: Date = new Date()): boolean {
  return !!companion.away_until && new Date(companion.away_until) > now;
}

export function benchOf(data: CompanionsResponse, now: Date = new Date()): CompanionData[] {
  return data.companions.filter(
    (c) => c.unlocked && c.id !== data.active?.companion_id && !isAway(c, now),
  );
}

// `specialty: any` fits every expedition (a generalist). It still counts toward the
// odds, but "Chicken knows this place" on every card is noise, so only true specialists
// get called out on the board.
export function isGeneralist(companion: CompanionData): boolean {
  return companion.specialty === 'any';
}

export function specialistsFor(
  offer: ExpeditionOffer,
  companions: CompanionData[],
  { includeGeneralists = false } = {},
): CompanionData[] {
  return companions.filter(
    (c) => offer.specialists.includes(c.id) && (includeGeneralists || !isGeneralist(c)),
  );
}

// Difficulty pips (1-4), read off the base odds so expeditions.yaml stays the one place
// difficulty is tuned: lost sectors 80% = 1 ... dungeons 50% = 4
export const MAX_DIFFICULTY = 4;
export function difficultyOf(baseSuccess: number): number {
  if (baseSuccess >= 0.8) return 1;
  if (baseSuccess >= 0.7) return 2;
  if (baseSuccess >= 0.6) return 3;
  return 4;
}
