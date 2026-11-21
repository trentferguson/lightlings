// The companion's "brain": what mood it's in and what it wants to say, worked out from
// data the app already has (recent completions + recent runs). Nothing is stored -
// "news" is just the most notable thing from the last two days, so it can come up again.
import type { BondLogEntry, CompanionData, FeedItem, LineEvent, Wish } from '@/lib/api';
import { variantLabel } from '@/lib/format';

const NEWS_WINDOW_MS = 48 * 3_600_000;
const RECENT_MS = 24 * 3_600_000;

// Asleep between these local hours (midnight up to, not including, 6am)
const SLEEP_FROM_HOUR = 0;
const SLEEP_UNTIL_HOUR = 6;

const IDLE_CHANCE = 0.35;

export type Mood = 'asleep' | 'excited' | 'happy' | 'calm';

export type News = {
  event: LineEvent;
  vars: Record<string, string>;
  at: number;
  // For 'perk' news: the trait that boosted the run, so it can say that trait's lines
  traitId?: string | null;
};

export function isNight(now: Date = new Date()): boolean {
  const hour = now.getHours();
  return hour >= SLEEP_FROM_HOUR && hour < SLEEP_UNTIL_HOUR;
}

// Most notable recent thing, best first: a new goal completion, a personal best, a run
// its trait boosted (its favorite thing), solo+deathless / solo / deathless runs, then
// any run. `canSay` skips events the companion has no lines for, so it falls through
// (for 'perk' it's also given the trait, which may have lines of its own).
export function pickNews(
  recent: FeedItem[],
  runs: BondLogEntry[],
  now: Date = new Date(),
  canSay: (event: LineEvent, traitId?: string | null) => boolean = () => true,
): News | null {
  const since = now.getTime() - NEWS_WINDOW_MS;
  const fresh = (iso: string) => new Date(iso).getTime() >= since;

  const completion = recent
    .filter((c) => fresh(c.completed_at))
    .sort((a, b) => Date.parse(b.completed_at) - Date.parse(a.completed_at))[0];
  if (completion) {
    return {
      event: 'completion',
      vars: { activity: completion.content_name, goal: variantLabel(completion.variant) },
      at: Date.parse(completion.completed_at),
    };
  }

  const freshRuns = runs.filter((r) => fresh(r.period));
  const has = (r: BondLogEntry, tag: BondLogEntry['tags'][number]) => r.tags.includes(tag);
  const ranks: [LineEvent, (r: BondLogEntry) => boolean][] = [
    ['personal_best', (r) => has(r, 'personal_best')],
    ['perk', (r) => has(r, 'perk')],
    ['solo_deathless', (r) => has(r, 'solo') && has(r, 'deathless')],
    ['solo', (r) => has(r, 'solo')],
    ['deathless', (r) => has(r, 'deathless')],
    ['run', () => true],
  ];
  for (const [event, matches] of ranks) {
    const run = freshRuns
      .filter((r) => matches(r) && canSay(event, event === 'perk' ? r.trait_id : undefined))
      .sort((a, b) => Date.parse(b.period) - Date.parse(a.period))[0];
    if (run) {
      return {
        event,
        vars: { activity: run.activity_name },
        at: Date.parse(run.period),
        traitId: event === 'perk' ? run.trait_id : undefined,
      };
    }
  }
  return null;
}

// The lines it can say for an event: a trait's own lines for news about a run that trait
// boosted, otherwise the event's pool
export function linesFor(
  companion: CompanionData,
  event: LineEvent,
  traitId?: string | null,
): string[] {
  if (event === 'perk' && traitId) {
    const own = companion.traits.find((t) => t.id === traitId)?.lines ?? [];
    if (own.length) return own;
  }
  return companion.lines[event] ?? [];
}

function newsLine(companion: CompanionData, news: News, previous?: string | null) {
  return pickFrom(linesFor(companion, news.event, news.traitId), news.vars, previous);
}

export function moodFor(
  news: News | null,
  recent: FeedItem[],
  runs: BondLogEntry[],
  now: Date = new Date(),
): Mood {
  if (isNight(now)) return 'asleep';
  const since = now.getTime() - RECENT_MS;
  // Something big in the last day: a completion, a PB, its favorite kind of run, or a
  // solo deathless run
  const big: LineEvent[] = ['completion', 'personal_best', 'perk', 'solo_deathless'];
  if (news && news.at >= since && big.includes(news.event)) return 'excited';
  const playedRecently =
    runs.some((r) => Date.parse(r.period) >= since) ||
    recent.some((c) => Date.parse(c.completed_at) >= since);
  return playedRecently ? 'happy' : 'calm';
}

export function fillLine(template: string, vars: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (match, key: string) => vars[key] ?? match);
}

export function pickLine(
  companion: CompanionData,
  event: LineEvent,
  vars: Record<string, string> = {},
  previous?: string | null,
): string | null {
  return pickFrom(companion.lines[event] ?? [], vars, previous);
}

function pickFrom(
  pool: string[],
  vars: Record<string, string>,
  previous?: string | null,
): string | null {
  if (!pool.length) return null;
  const options = pool.length > 1 ? pool.filter((l) => fillLine(l, vars) !== previous) : pool;
  const line = options[Math.floor(Math.random() * options.length)];
  return fillLine(line, vars);
}

const WISH_CHANCE = 0.5;
const FRIEND_AWAY_CHANCE = 0.5;

function idleLine(
  companion: CompanionData,
  friendAway: string | null,
  previous?: string | null,
): string | null {
  if (friendAway && Math.random() < FRIEND_AWAY_CHANCE) {
    const line = pickLine(companion, 'friend_away', { friend: friendAway }, previous);
    if (line) return line;
  }
  return pickLine(companion, 'idle', {}, previous);
}

// What to say when the home screen opens, in priority order: the news, a nudge if its
// wish came true, sometimes the wish itself or an idle line, otherwise nothing. Asleep
// companions don't talk until tapped. `friendAway` is its expedition friend's name
// while they're away, or null.
export function openingLine(
  companion: CompanionData,
  mood: Mood,
  news: News | null,
  wish: Wish | null,
  friendAway: string | null = null,
): string | null {
  if (mood === 'asleep') return null;
  if (news) return newsLine(companion, news);
  if (wish?.complete) return pickLine(companion, 'wish_ready') ?? wish.text;
  if (wish && Math.random() < WISH_CHANCE) return wish.text;
  return Math.random() < IDLE_CHANCE ? idleLine(companion, friendAway) : null;
}

// What to say when tapped (awake): mostly affection, sometimes the news again, its wish
// or idle chatter
export function tapLine(
  companion: CompanionData,
  news: News | null,
  wish: Wish | null,
  previous: string | null,
  friendAway: string | null = null,
): string | null {
  const roll = Math.random();
  if (news && roll < 0.2) return newsLine(companion, news, previous);
  if (wish && roll < 0.35) {
    const line = wish.complete ? pickLine(companion, 'wish_ready', {}, previous) : wish.text;
    if (line && line !== previous) return line;
  }
  if (roll < 0.5) return idleLine(companion, friendAway, previous);
  return pickLine(companion, 'pet', {}, previous);
}
