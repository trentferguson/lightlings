// Thin client for the Lightlings backend.
// Response types mirror lightlings/web/schemas.py.
import { APP_VERSION, requireUpdate } from '@/lib/app-version';
import { clearSession, sessionToken } from '@/lib/session';

// Must be referenced with dot notation so Expo can inline it at build time
const API_URL = process.env.EXPO_PUBLIC_API_URL;
// A self-hosted backend's LL_API_TOKEN, if it has one. EXPO_PUBLIC_ values sit in the
// app bundle in plain text - fine for a personal build. Hosted servers use the sign-in
// session instead (lib/session.ts).
const API_TOKEN = process.env.EXPO_PUBLIC_API_TOKEN;

const TIMEOUT_MS = 15_000;

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status?: number,
    readonly code?: string,
  ) {
    super(message);
  }
}

// No answer, or the server's broken (5xx): what "Can't reach Lightlings" is for
export function serverUnreachable(err: unknown): boolean {
  return err instanceof ApiError && (err.status === undefined || err.status >= 500);
}

export function apiUrl(): string | undefined {
  return API_URL;
}

export async function request<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs: number = TIMEOUT_MS,
): Promise<T> {
  if (!API_URL) {
    throw new ApiError('EXPO_PUBLIC_API_URL is not set - add it to app/.env.local');
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  const session = sessionToken();
  const token = session ?? API_TOKEN;
  let resp: Response;
  try {
    resp = await fetch(`${API_URL}${path}`, {
      ...init,
      signal: controller.signal,
      headers: {
        Accept: 'application/json',
        'X-App-Version': APP_VERSION,
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError("Can't reach Lightlings. Check your connection and try again.");
  } finally {
    clearTimeout(timer);
  }

  const body = await resp.json().catch(() => null);
  if (resp.status === 401 && session && session === sessionToken()) {
    // Expired or signed out elsewhere: back to the sign-in screen
    await clearSession();
  }
  if (resp.status === 426 && body?.detail?.code === 'update_required') {
    requireUpdate(body.detail.update_url ?? null);
  }
  if (!resp.ok) {
    // FastAPI errors are {"detail": "..."} or {"detail": {"code", "message"}}
    const detail = body?.detail;
    const message = typeof detail === 'string' ? detail : detail?.message;
    throw new ApiError(message ?? `HTTP ${resp.status}`, resp.status, detail?.code);
  }
  return body as T;
}


export type HealthComponent = {
  ok: boolean;
  error: string | null;
  details: Record<string, unknown> | null;
};

export type HealthResponse = {
  ok: boolean;
  mode: 'selfhost' | 'hosted';
  components: Record<string, HealthComponent>;
};

export type Level = {
  level: number;
  total_xp: number;
  xp_into_level: number;
  xp_for_next_level: number;
};

export type Goal = {
  id: string;
  variant: string;
  xp: number;
  verify_method: 'record' | 'activity' | null;
  completed: boolean;
  source: 'verified' | 'manual' | null;
  implied_by: string | null;
  completed_at: string | null;
  before_tracking: boolean;
  // Only goals the user ticked themselves can be unticked
  manually_checked: boolean;
};

export type Content = {
  id: string;
  kind: string;
  name: string;
  expansion: string | null;
  // Destination, e.g. "Europa" - for grouping lost sectors and Solo Ops
  location: string | null;
  available: boolean;
  goals: Goal[];
  children: Content[];
  completed_goals: number;
  total_goals: number;
  xp_earned: number;
  xp_total: number;
};

export type FeedItem = {
  goal_id: string;
  content_id: string;
  content_name: string;
  // dungeon, mission, lost_sector... (missing from older servers)
  kind?: string;
  parent_name: string | null;
  variant: string;
  completed_at: string;
  source: 'verified' | 'manual';
  xp: number;
  implied: string[];
};


// The icon's name, and its 15x15 art (rows of '.', 'x' dim, 'X' full) for the crest
export type SealIcon = string;

export type TitleInfo = {
  seal_id: string;
  title: string;
  color: string;
  icon: SealIcon;
  art: string[];
};

export type SealObjective = {
  name: string;
  description: string;
  progress: number;
  target: number;
  complete: boolean;
};

export type Seal = {
  id: string;
  name: string;
  title: string;
  color: string;
  icon: SealIcon;
  art: string[];
  objectives: SealObjective[];
  completed: number;
  total: number;
  complete: boolean;
};

export type TriumphsResponse = {
  seals: Seal[];
  title: TitleInfo | null;
};

export type Summary = {
  level: Level;
  recent: FeedItem[];
  // Not yet celebrated (oldest first) - ack with api.markSeen
  unseen: FeedItem[];
  progress: { kind: string; completed: number; total: number }[];
  account_name: string | null;
  last_synced_at: string | null;
  title: TitleInfo | null;
  // null until chosen in onboarding
  history_mode: HistoryMode | null;
  // Why the last sync failed (a banner on Home); null once a sync works
  sync_problem: SyncProblem | null;
};

// reauth: sign in to Bungie again. maintenance / bungie: Bungie down or not answering.
export type SyncProblem = 'reauth' | 'maintenance' | 'bungie';

// full: your Destiny history counts. fresh: only what you do from signing up on.
export type HistoryMode = 'full' | 'fresh';

export type HistoryStart = {
  level: number;
  completions: number;
  companions: number;
  habitats: number;
};

export type HistoryView = {
  mode: HistoryMode | null;
  // Where each choice would start you right now (null from historyMode)
  preview: Record<HistoryMode, HistoryStart> | null;
};

export type MatchChanges = { added: string[]; removed: string[]; updated: string[] };

export type CheckResponse = { changes: MatchChanges; level: Level };

export type SyncRun = {
  id: number;
  started_at: string;
  finished_at: string | null;
  // partial: some characters or PGCRs failed, the rest synced
  status: 'running' | 'success' | 'partial' | 'error';
  error_message: string | null;
  error_code: 'bungie_reauth_required' | 'bungie_maintenance' | 'bungie_error' | 'error' | null;
  first_sync: boolean;
  records_newly_completed: number;
  // Counts update while it runs, so they double as progress
  activities_added: number;
  pgcrs_fetched: number;
  completions_added: number;
};

// started: false = a sync already running, or one that finished under a minute ago
export type SyncStart = { started: boolean; run: SyncRun };

export type Bond = {
  // This round's level - starts over at 1 after each prestige
  level: number;
  total_xp: number;
  xp_into_level: number;
  // null at max Bond
  xp_for_next_level: number | null;
  prestige: number;
  // Highest level ever reached - what skins check
  best_level: number;
};


export type Trinket = {
  id: string;
  name: string;
  flavor: string;
  rarity: string;
  rarity_name: string;
  color: string;
  width: number;
  height: number;
  palette: string[];
  rows: string[];
  ability: TrinketAbility | null;
  // Set on level gifts: yours on reaching this player level. Missing from older servers.
  gift_level?: number | null;
};

export type TrinketAbility = {
  name: string;
  description: string;
  effect:
    | 'success'
    | 'loot_chance'
    | 'rarity_boost'
    | 'faster'
    | 'salvage'
    | 'comms_relay'
    | 'new_stock'
    | 'honorary_specialist'
    | 'friendship_bracelet'
    | 'rarity_floor'
    | 'second_chance'
    | 'echo';
  // A number, true for the on/off effects, a rarity id for rarity_floor
  value: number | boolean | string;
  // Ready to show: "+3%", "×1.2", "-25%", "No repeats", "up to +8%"
  value_label: string;
  // Expedition kinds it works on; empty = every one
  kinds: string[];
  // When it works ("Fri–Mon", "Alone", "+2% per teammate"); null = always
  condition: string | null;
};

export type CarriedTrinket = {
  companion_id: string;
  trinket_id: string;
  name: string;
  rarity: string;
  rarity_name: string;
  color: string;
  ability: TrinketAbility;
  // Its conditions hold for this fireteam; an inactive one adds nothing
  active: boolean;
  // What it adds on this trip
  value_label: string;
};

// Spot -> the trinket shown there (null = empty). "left" unlocks with prestige.
export type TrinketDisplay = { right: Trinket | null; left: Trinket | null };
export type DisplaySpot = keyof TrinketDisplay;

export type CollectionTrinket = Trinket & {
  // Where it drops, in words ("Dungeon expeditions")
  sources: string[];
  found: boolean;
  count: number;
  first_found: { at: string; finder: string; activity: string } | null;
};

export type CollectionResponse = {
  rarities: { id: string; name: string; color: string }[];
  trinkets: CollectionTrinket[];
  found: number;
  total: number;
};

// What a skin or aura needs, as the server checks it. unlock_label says it all
// ("Bond 10", "Prestige 1", "Lone Wolf seal"); null = free.
export type UnlockFields = {
  bond_level: number;
  prestige: number;
  seal: string | null;
  unlock_label: string | null;
};

// One step of an animated skin (lightlings/core/skin_effects.py). Colors are keyed by the
// sprite's own "#RRGGBBAA" colors, like a skin's `colors`.
export type SkinEffect =
  | { kind: 'pulse'; to: Record<string, string>; ms: number; stagger_ms: number }
  | {
      kind: 'cycle';
      colors: Record<string, string[]>;
      ms: number;
      fade_ms: number;
      stagger_ms: number;
    }
  | {
      kind: 'shimmer';
      order: string[];
      color: string;
      every_ms: number;
      ms: number;
      strength: number;
    }
  | {
      kind: 'flash';
      color: string;
      colors: string[] | null;
      every_ms: number;
      ms: number;
      times: number;
    }
  | { kind: 'flicker'; colors: Record<string, string[]>; speed: number }
  | {
      kind: 'hue';
      colors: string[] | null;
      ms: number;
      spread: number;
      strength: number;
    };

export type CompanionVariant = UnlockFields & {
  id: string;
  name: string;
  unlocked: boolean;
  // Original "#RRGGBBAA" -> replacement
  colors: Record<string, string>;
  // Empty for a still skin. Missing from servers older than animated skins.
  animate?: SkinEffect[];
};

// An effect drawn around a companion - see content/auras/auras.yaml. Account-wide:
// unlocked once, any companion can wear it.
export type Aura = UnlockFields & {
  id: string;
  name: string;
  description: string;
  // What the app draws (AURA_KINDS in lib/auras.ts); an unknown kind draws nothing
  kind: string;
  // Overrides for the kind's own colors, "#RRGGBBAA"
  colors: string[];
  player_level: number;
  unlocked: boolean;
};

export type CompanionData = {
  id: string;
  // The name you gave it, or its species if you haven't renamed it
  name: string;
  species: string;
  unlock_level: number;
  unlocked: boolean;
  bond: Bond;
  width: number;
  height: number;
  palette: string[];
  frames: { name: string; rows: string[] }[];
  // How long each idle frame shows (ms): one for all, or one per idle frame.
  // companion.yaml `idle_ms`, default 550
  idle_ms?: number | number[];
  // Top-center of its head [x, y] in sprite pixels, where auras like the halo sit.
  // null (or an older server) = the middle of the sprite.
  head?: [number, number] | null;
  variants: CompanionVariant[];
  // Speech lines by event (shared pool + its own). Templates use {activity} / {goal}.
  lines: Partial<Record<LineEvent, string[]>>;
  look: string;
  habitat: string | null;
  // The aura it wears (an id in CompanionsResponse.auras), or null
  aura?: string | null;
  traits: Trait[];
  loves: string | null;
  // Expedition home turf: Bond categories (bond.yaml ids), or 'any' for an all-rounder
  specialty: string[] | 'any';
  // When it's back from an expedition, or null if it's home. Away = can't equip.
  away_until: string | null;
  display: TrinketDisplay;
  // 1, or 2 once prestiged
  display_slots: number;
  // Who it's been on expeditions with, closest first (the first is its best friend)
  friends: CompanionFriend[];
};

// Two companions who've been on expeditions together. Nothing stored - it's counted
// from collected expeditions.
export type Friendship = {
  companion_ids: string[];
  trips: number;
  // Tier name ("Squadmates"...), or null before the first tier
  tier: string | null;
  // 1 = the first tier, 0 = none yet; out of tier_count
  tier_rank: number;
  tier_count: number;
  bonus: number;
  next_tier: string | null;
  next_at: number | null;
  // Previews only: false when this pair's bonus doesn't count (only the strongest few do)
  counts?: boolean;
};

// A friendship seen from one companion: companion_id is the other one
export type CompanionFriend = Friendship & { companion_id: string };

// A rule a companion has: "when <hook>, if <conditions>, then <effect>". The server
// works out what applies; the app shows them.
export type Trait = {
  id: string;
  name: string;
  description: string;
  // The signature trait's pixel icon (PIXEL_ICONS); null = the star
  icon: string | null;
  // When it acts: 'run' = Bond from runs (never player XP)
  hook: 'run';
  value_label: string;
  // Unlocks at this Bond level (highest ever reached)...
  min_bond: number;
  // ...or after this many prestiges
  prestige: number;
  unlocked: boolean;
  // Said after a run this trait boosted; empty = the companion's shared 'perk' lines
  lines: string[];
};

// A scene a companion can live in - see content/habitats/habitats.yaml.
// Colors are #RRGGBB or #RRGGBBAA.
export type Habitat = {
  id: string;
  name: string;
  unlock_level: number;
  unlocked: boolean;
  sky: string[];
  glow: string;
  glow_secondary: string | null;
  ground: string;
  stars: string;
  bright_stars: string;
  star_opacity: number;
  decor: ('skyline' | 'traveler' | 'motes' | 'snow' | 'lights' | 'rain' | 'bloom')[];
  decor_color: string | null;
  // Missing from older servers
  window_colors?: string[] | null;
  traveler_scale?: number;
};

export type LineEvent =
  | 'completion'
  | 'personal_best'
  | 'solo_deathless'
  | 'solo'
  | 'deathless'
  | 'run'
  | 'perk'
  | 'wish_ready'
  | 'friend_away'
  | 'idle'
  | 'pet'
  | 'asleep'
  | 'settings';

export type AccountInfo = {
  display_name: string | null;
  // "Steam", "PlayStation"...
  platform: string | null;
  tracking_started_at: string | null;
};

export type CompanionSelection = { companion_id: string; variant_id: string };

export type CompanionsResponse = {
  level: number;
  active: CompanionSelection | null;
  companions: CompanionData[];
  // Every habitat (default first), with whether your level has unlocked it
  habitats: Habitat[];
  // Every aura, with whether you've unlocked it. Missing from older servers.
  auras?: Aura[];
  max_name_length: number;
};

export type Bounty = {
  id: string;
  name: string;
  description: string;
  count: number;
  progress: number;
  bond_xp: number;
  complete: boolean;
  claimed: boolean;
};

export type BondLogEntry = {
  instance_id: number;
  period: string;
  companion_id: string;
  activity_name: string;
  category_name: string;
  base_xp: number;
  // Every bonus/penalty applied, e.g. { label: 'Solo', factor: 1.5 }
  modifiers: { label: string; factor: number }[];
  xp: number;
  // Stable keys for the same modifiers - match on these, not the labels
  // ('perk' = one of the equipped companion's traits applied)
  tags: ('solo' | 'deathless' | 'personal_best' | 'first_this_week' | 'joined_midway' | 'perk')[];
  // Which trait boosted it, when 'perk' is in tags
  trait_id: string | null;
};

export type BountiesResponse = { week_start: string; week_end: string; bounties: Bounty[] };

// Granting a wish makes the companion wish for something new, up to daily_limit a day
export type WishPart = {
  text: string;
  highlight: boolean;
};

export type Wish = {
  id: string;
  // In the companion's voice, e.g. "I wish we could explore a lost sector!" - the whole
  // line, plain (what the bubble says)
  text: string;
  // The same line split for the wish card: a small lead-in ("I wish we could"),
  // then the rest with the key words highlighted. Missing from older servers.
  lead?: string | null;
  parts?: WishPart[];
  count: number;
  progress: number;
  bond_xp: number;
  complete: boolean;
  // Only runs finished after this count toward it
  made_at: string;
};

export type WishState = {
  day_start: string;
  day_end: string;
  granted_today: number;
  // Wishes per day (0 if the server has no wish pool configured)
  daily_limit: number;
  // null if there's no wish pool, or every wish for today is granted
  wish: Wish | null;
};

export type WishGrantResponse = ClaimResponse & { next: WishState };

export type ClaimResponse = {
  companion_id: string;
  bond_xp: number;
  bond_before: Bond;
  bond_after: Bond;
};


// One spot on today's board (refreshes at the daily reset)
export type ExpeditionOffer = {
  slot: number;
  content_id: string;
  activity: string;
  location: string | null;
  kind: string;
  type_name: string;
  // Most companions that can go
  fireteam: number;
  // The bonus for each team size (index 0 = one companion), before the Bond weight
  fireteam_bonus?: number[];
  hours: number;
  base_success: number;
  bond_xp: number;
  loot_chance: number;
  specialists: string[];
  sent: boolean;
};

// What an expedition brought home: the rarity (an engram's color) shows once they're
// back; the trinket itself once the report is collected
export type ExpeditionLoot = {
  rarity: string;
  rarity_name: string;
  color: string;
  // Companion name
  finder: string;
  trinket: Trinket | null;
};

export type Expedition = {
  id: number;
  content_id: string;
  activity: string;
  kind: string;
  type_name: string;
  companion_ids: string[];
  sent_at: string;
  // Sooner than base_returns_at by every run you've finished since they left
  returns_at: string;
  base_returns_at: string;
  runs_counted: number;
  chance: number;
  status: 'away' | 'returned' | 'collected';
  // Secret (null) until they're back
  success: boolean | null;
  bond_xp: number | null;
  report: string[] | null;
  // null until they're back, or if they found nothing
  loot: ExpeditionLoot | null;
  // Raids only, once they're back
  raid?: RaidProgress | null;
};

// A raid encounter as the offer shows it: name is null for a boss nobody has reached
export type RaidEncounterPreview = { name: string | null; boss: boolean };

export type RaidOffer = ExpeditionOffer & {
  encounters: RaidEncounterPreview[];
  // How the latest earlier try at this raid went
  last_time: {
    cleared: number;
    total: number;
    wiped_at: string | null;
    wiped_attempts: number | null;
  } | null;
  // The best odds anyone on the bench could get; null once it's sent
  best_chance: number | null;
};

export type RaidView = {
  status: 'locked' | 'open' | 'sent';
  unlock_level: number;
  week_start: string;
  week_end: string;
  // null while locked
  offer: RaidOffer | null;
  expedition_id: number | null;
  // Once this week's raid is back
  result: 'cleared' | 'wiped' | null;
  cleared: number | null;
};

// How far a raid got - only the encounters they reached
export type RaidProgress = {
  total: number;
  cleared: number;
  encounters: {
    name: string;
    boss: boolean;
    result: 'cleared' | 'wiped';
    // Tries it took, or wipes before they gave up
    attempts: number;
    // Only the encounter that decided it (the wipe, or the last on a clear) has one
    line: string | null;
  }[];
};

export type ExpeditionsResponse = {
  day_start: string;
  day_end: string;
  offers: ExpeditionOffer[];
  expeditions: Expedition[];
  friendships: Friendship[];
  // This week's raid; missing from older servers, null when none are set up
  raid?: RaidView | null;
};

// chance is null when this fireteam can't go - problem says why. friends: each
// pair on the fireteam (their bonus is already in chance).
export type ChancePart = {
  // rewind: a rewind trinket's second try at the odds (after the cap)
  kind: 'base' | 'fireteam' | 'specialty' | 'friends' | 'trinkets' | 'cap' | 'rewind';
  // Negative for "cap" (the total was over the cap)
  amount: number;
  // fireteam only: the team's average best Bond level, which scaled it
  avg_bond?: number | null;
};

export type ExpeditionPreview = {
  chance: number | null;
  problem: string | null;
  // Where chance comes from; the amounts add up to it (missing from older servers)
  breakdown?: ChancePart[];
  friends: Friendship[];
  // Trinkets the fireteam would bring (already in chance, hours and loot_chance)
  trinkets?: CarriedTrinket[];
  // The trip length and the chance of a trinket on success, after abilities;
  // null if this fireteam can't go
  hours?: number | null;
  loot_chance?: number | null;
};

export type ExpeditionCollectResponse = {
  expedition: Expedition;
  bond_before: Record<string, Bond>;
  bond_after: Record<string, Bond>;
  friendship_ups: Friendship[];
  // Shown in the report and already marked seen, so no popup follows
  bond_ups: BondUp[];
};

export type BondUp = {
  companion_id: string;
  companion_name: string;
  from_level: number;
  to_level: number;
  variants_unlocked: { id: string; name: string }[];
};

export type Celebrations = {
  completions: FeedItem[];
  bounties_ready: { id: string; name: string; bond_xp: number }[];
  bond_ups: BondUp[];
  level_up: { from_level: number; to_level: number } | null;
  companions_unlocked: { id: string; name: string; unlock_level: number }[];
  // Missing from older servers
  trinkets_gifted?: Trinket[];
  seals_completed: { id: string; name: string; title: string; color: string; icon: SealIcon; art: string[] }[];
  week_start: string;
};

export type CelebrationsAck = {
  goal_ids: string[];
  level: number | null;
  bond_levels: Record<string, number>;
  bounty_ids: string[];
  week_start: string;
  seal_ids: string[];
};


const goalPath = (goalId: string) => `/api/goals/${encodeURIComponent(goalId)}/check`;

// What only changes with the content - sprites and speech lines, ~95% of the companions
// list - comes from GET /api/companions/assets once per `assets_version` and is merged
// back in, so screens still get whole CompanionData
type CompanionAssets = Pick<
  CompanionData,
  'width' | 'height' | 'palette' | 'frames' | 'idle_ms' | 'lines'
>;
type AssetsResponse = { version: string; companions: Record<string, CompanionAssets> };
type LeanCompanionsResponse = Omit<CompanionsResponse, 'companions'> & {
  companions: (Omit<CompanionData, keyof CompanionAssets> & Partial<CompanionAssets>)[];
  // Missing from servers older than the split, which send the whole list anyway
  assets_version?: string;
};

let assets: { version: string; response: Promise<AssetsResponse> } | null = null;

function companionAssets(version: string): Promise<AssetsResponse> {
  if (assets?.version !== version) {
    const response = request<AssetsResponse>('/api/companions/assets');
    const entry = { version, response };
    assets = entry;
    // A failed download shouldn't stick: the next call tries again
    response.catch(() => {
      if (assets === entry) assets = null;
    });
  }
  return assets!.response;
}

async function companions(): Promise<CompanionsResponse> {
  const lean = await request<LeanCompanionsResponse>('/api/companions?assets=false');
  if (!lean.assets_version) return lean as CompanionsResponse;
  let { companions: byId } = await companionAssets(lean.assets_version);
  // Content changed between the two requests: fetch the assets once more
  if (lean.companions.some((c) => !byId[c.id])) {
    assets = null;
    ({ companions: byId } = await companionAssets(lean.assets_version));
  }
  return {
    ...lean,
    companions: lean.companions.filter((c) => byId[c.id]).map((c) => ({ ...c, ...byId[c.id] })),
  };
}

export const api = {
  health: () => request<HealthResponse>('/api/health'),
  summary: () => request<Summary>('/api/summary'),
  byKind: (kind: string) => request<Content[]>(`/api/content?kind=${encodeURIComponent(kind)}`),
  dungeons: () => api.byKind('dungeon'),
  campaigns: () => api.byKind('campaign'),
  content: (id: string) => request<Content>(`/api/content/${encodeURIComponent(id)}`),
  check: (goalId: string) => request<CheckResponse>(goalPath(goalId), { method: 'POST' }),
  uncheck: (goalId: string) => request<CheckResponse>(goalPath(goalId), { method: 'DELETE' }),
  // Answers at once; follow the run with syncRun (lib/sync.ts does both)
  sync: () => request<SyncStart>('/api/sync', { method: 'POST' }),
  syncRun: (id: number) => request<SyncRun>(`/api/sync/runs/${id}`),
  // For traits like "runs after 10pm": the server's LL_TIMEZONE can't fit every player
  setTimezone: (timezone: string) =>
    request<null>('/api/settings/timezone', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ timezone }),
    }),
  account: () => request<AccountInfo>('/api/settings/account'),
  history: () => request<HistoryView>('/api/settings/history'),
  // Just the mode, quickly: asked on every launch, and it holds the splash screen
  historyMode: () => request<HistoryView>('/api/settings/history?preview=false', {}, 5_000),
  setHistory: (mode: HistoryMode) =>
    request<HistoryView>('/api/settings/history', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode }),
    }),
  companions: () => companions(),
  bounties: () => request<BountiesResponse>('/api/bounties'),
  celebrations: () => request<Celebrations>('/api/celebrations'),
  ackCelebrations: (body: CelebrationsAck) =>
    request<{ ok: boolean }>('/api/celebrations/ack', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  bondLog: (companionId: string) =>
    request<BondLogEntry[]>(`/api/bond/log?companion_id=${encodeURIComponent(companionId)}&limit=15`),
  // Every companion's recent runs, newest first - stable (no args) so it works
  // with useApiData; the home screen filters to the active companion
  recentRuns: () => request<BondLogEntry[]>('/api/bond/log?limit=25'),
  claimBounty: (id: string) =>
    request<ClaimResponse>(`/api/bounties/${encodeURIComponent(id)}/claim`, { method: 'POST' }),
  wish: () => request<WishState>('/api/wish'),
  grantWish: () => request<WishGrantResponse>('/api/wish/grant', { method: 'POST' }),
  setHabitat: (companionId: string, habitatId: string) =>
    request<{ companion_id: string; habitat_id: string }>(
      `/api/companions/${encodeURIComponent(companionId)}/habitat`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ habitat_id: habitatId }),
      },
    ),
  // null takes its aura off
  setAura: (companionId: string, auraId: string | null) =>
    request<{ companion_id: string; aura_id: string | null }>(
      `/api/companions/${encodeURIComponent(companionId)}/aura`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ aura_id: auraId }),
      },
    ),
  // Leave out variant_id to put the companion back in its last chosen look
  setActiveCompanion: (selection: { companion_id: string; variant_id?: string }) =>
    request<{ active: CompanionSelection }>('/api/companions/active', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(selection),
    }),
  expeditions: () => request<ExpeditionsResponse>('/api/expeditions'),
  trinkets: () => request<CollectionResponse>('/api/trinkets'),
  triumphs: () => request<TriumphsResponse>('/api/triumphs'),
  // null takes the title off
  setTitle: (sealId: string | null) =>
    request<TitleInfo | null>('/api/triumphs/title', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ seal_id: sealId }),
    }),
  setDisplay: (companionId: string, spots: { right: string | null; left: string | null }) =>
    request<{ companion_id: string; display: TrinketDisplay }>(
      `/api/companions/${encodeURIComponent(companionId)}/display`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(spots),
      },
    ),
  // null (or blank) goes back to its species name
  renameCompanion: (companionId: string, name: string | null) =>
    request<{ companion_id: string; name: string; species: string }>(
      `/api/companions/${encodeURIComponent(companionId)}/name`,
      {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      },
    ),
  prestige: (companionId: string) =>
    request<{ companion_id: string; bond_before: Bond; bond_after: Bond }>(
      `/api/companions/${encodeURIComponent(companionId)}/prestige`,
      { method: 'POST' },
    ),
  previewExpedition: (slot: number, companionIds: string[]) =>
    request<ExpeditionPreview>(`/api/expeditions/${slot}/preview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ companion_ids: companionIds }),
    }),
  sendExpedition: (slot: number, companionIds: string[]) =>
    request<Expedition>(`/api/expeditions/${slot}/send`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ companion_ids: companionIds }),
    }),
  collectExpedition: (id: number) =>
    request<ExpeditionCollectResponse>(`/api/expeditions/${id}/collect`, { method: 'POST' }),
  markSeen: (goalIds: string[]) =>
    request<{ marked: number }>('/api/completions/seen', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ goal_ids: goalIds }),
    }),
};
