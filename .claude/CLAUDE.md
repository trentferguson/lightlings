# Lightlings

A cozy Destiny 2 companion app with a content checklist built in. A FastAPI backend syncs with the Bungie API; an Expo (React Native) iPhone app shows it. Two progressions run side by side:
- **The checklist** (one-time completions) earns **player XP and level**, which unlocks companions and habitats.
- **Playing with a companion** (every run, plus wishes, bounties and expeditions) earns that companion **Bond**, which unlocks skins and traits and leads to prestige.

Collections (trinkets, seals and titles) sit on top of both.

Today it's self-hosted for one user. A hosted, multi-user App Store release is planned; see `docs/hosting-plan.md`, `docs/hosting-review.md` and `docs/release-plan.md`. The original brief, `docs/BRIEF.md`, predates the pivot from a solo tracker, so read it as history. The whole `docs/` folder is gitignored, so it exists only on this PC.

**Adding content** (activities, companions, dialogue, habitats, wishes, bounties, expeditions, trinkets, seals): follow the step-by-step guides in `docs/guides/` - keep them up to date when a content format changes. Pricing rules: `docs/other/balance.md`.

## Tech Stack

**Backend:** Python 3.12+, FastAPI, SQLAlchemy 2.0, Alembic (migrations), SQLite (WAL), Pydantic, APScheduler 3.x
**App:** Expo SDK 58, React Native, TypeScript, Expo Router (native tabs) — see `app/AGENTS.md`
**Testing:** pytest; Ruff for lint
**Dev environment:** Windows, no Mac — the app runs on iPhone via Expo Go; iOS builds go through EAS

## Project Structure

```
lightlings/
├── content/                    # Catalog YAML (content/*.yaml) + game config in subfolders (companions, bond, wishes...)
├── lightlings/       # Backend (layout mirrors homescreen-hero)
│   ├── core/
│   │   ├── config/             # Env-based config (LL_* vars, _FILE secrets, .env)
│   │   ├── db/                 # context.py (whose database), session, models, account helpers; migrate.py + migrations/ (Alembic, run by init_db)
│   │   ├── integrations/       # bungie_client.py - HTTP client, OAuth, retries
│   │   ├── bungie_auth.py      # Client factory, DB token store, account linking
│   │   ├── catalog.py          # content/*.yaml -> content + goals tables (parsed once, hashed, `renames:`)
│   │   ├── ready.py            # ensure_ready(user): migrate, catalog if changed, rematch, equip history
│   │   ├── sync.py             # Bungie -> raw facts (record_states, activity_runs, characters)
│   │   ├── matcher.py          # raw facts + manual_checks + catalog -> completions
│   │   ├── progress.py         # View building (content views, feed, unseen, XP)
│   │   ├── progression.py      # XP -> level curve (100% of the catalog = level 50)
│   │   ├── scheduler.py        # Background sync (APScheduler)
│   │   ├── companions.py, companion_state.py, traits.py, habitats.py   # the companion layer
│   │   ├── unlocks.py, skin_effects.py, auras.py                       # cosmetics: unlock rules, animated skins, auras
│   │   ├── bond.py, wishes.py, bounties.py, expeditions.py             # Bond and its sources
│   │   ├── trinkets.py, triumphs.py, celebrations.py                   # collections + celebrations
│   │   └── demo.py             # Demo account seeding and simulated runs
│   ├── web/                    # FastAPI app, routers, schemas, token auth dep
│   └── __main__.py             # CLI (see Common Commands)
├── app/                        # Expo app (src/app = routes, src/components, src/lib/api.ts)
├── tests/
├── site/                       # lightlings.app (Cloudflare Pages): landing, /privacy, /support - plain HTML, no third-party requests
├── spike/                      # Throwaway Bungie exploration (gitignored)
└── data/                       # Runtime SQLite DB (holds OAuth tokens) + logs (gitignored)
```

## Architecture

**The checklist** (tracking) has three layers, each written by exactly one step:
1. **Catalog** (`content`, `goals`) — parsed from `content/*.yaml` once per process and written into a database when its stored hash (`meta.catalog_hash`) differs (`core/ready.py`). Renaming an id needs a `renames:` entry (see `docs/guides/activities.md`).
2. **Raw Bungie facts** (`record_states`, `activity_runs`, `characters`, `bungie_account`) — written only by sync.
3. **Completions** — fully derived by the matcher from raw facts + `manual_checks` + catalog, then diffed into the table. Never written directly.

- **XP is never stored** — it's `SUM(goal.xp)` over completions; the level comes from `progression.py`.
- Variants imply lower variants (`solo_flawless` -> `solo`, `flawless` -> `clear`) with cumulative XP; `goal.implies` holds the full closure, resolved at load time.
- Evidence ranking in the matcher: verified > manual, own evidence > implied, then earliest.
- Verified and manual completions earn the **same XP**; "verified" is cosmetic.
- First-sync completions are flagged `before_tracking` (count for XP, hidden from the recent feed).
- **Onboarding** (app): `app/src/lib/onboarding.ts` asks `GET /api/settings/history?preview=false` on launch; a null mode shows `app/src/app/onboarding/` (first sync -> `start` import or fresh -> `progress` level vs Bond -> `companion` pick, or "Meet Chicken" when only one is unlocked - Chicken and Engram both unlock at level 1, so today everyone picks). The choice is only saved at the last step (`PUT /api/settings/history`), so quitting halfway starts over. The welcome screen is `sign-in.tsx`; its Chicken is bundled (`app/assets/welcome-chicken.json`, regenerate if the sprite changes). Celebrations are held until onboarding ends. Switching later is the "Starting point" row in Settings.
- **Settings** (app, `app/src/app/settings/`, the gear on Home): its own stack, each page drawing its own header (`app/src/components/settings-ui.tsx`: `SettingsPage`, `SettingsGroup`, `SettingsRow`) so the active companion can sit beside the title saying a `settings` line (lines.yaml). Rule: settings people change often are rows or toggles on the main page; rare or new ones get a row that opens a sub-page. Rows marked `soon` are placeholders for settings that don't exist yet (notifications). Speech bubbles and Haptics are per-phone, not per-account (`app/src/lib/device-settings.ts`, SecureStore); every haptic goes through `@/lib/haptics`, never `expo-haptics` directly. Speech bubbles off = no unprompted lines (opening line, wish announcements, the settings header); tapping the companion or a trinket still talks. Celebrations (`settings/celebrations.tsx`, also per-phone) picks which popups play (level, Bond, seal); the celebration host filters the rest out but still acks them, so they never replay. Readable font (Accessibility group, per-phone) is applied inside `ThemedText`: any text whose flattened style uses `Fonts.pixel` swaps to Geist at 0.8x size, so pixel text must go through `ThemedText` to respect it. Help & feedback and Privacy open the website's `/support` and `/privacy`. Account info comes from `GET /api/settings/account`.
- **History mode** (`bungie_account.history_mode`, `core/history.py`): `full` (history counts) or `fresh` (only what's done after `tracking_started_at`); `null` = not chosen yet, which counts as full and is the app's cue for onboarding. Fresh mode is a matcher filter, so **the completions table only ever holds what counts**: XP, unlocks, seals, celebrations and expedition destinations need no mode checks. Triumph goals re-earn in fresh mode from post-signup runs via the variant's `run:` rule (`goal.run_check`; triumph-only content lists `activities:`; guide: `docs/guides/activities.md`). Fresh personal bests start at tracking. `GET`/`PUT /api/settings/history` (with a dry-run `preview` of both modes); switching rematches and settles the celebration seen-markers (`settle_after_history_change`).
- API-found completions start `seen_at = NULL` until the app acknowledges them (`POST /api/completions/seen`).

**The companion game**, derived on top of the same raw facts:
- Companions are sprite folders in `content/companions/` (see its README). They unlock by **player level**; their color variants unlock by that companion's **Bond level**.
- Performance: the app asks for `GET /api/companions?assets=false` and merges in `GET /api/companions/assets` (sprites + speech lines, ~95% of the list), downloaded once per `assets_version` (`companions()` in `app/src/lib/api.ts`); the plain list still includes them for older builds. `useApiData` opens with the last response any screen got for the same fetcher (`app/src/lib/api-cache.ts`, cleared on sign-in/out). Sprites are one SVG path per color (`pixel-sprite.tsx`); lists of companions pass `still` so only one animates. Code that reads many preferences wraps itself in `preferences_snapshot()` (one query instead of a connection per read). Changes show before the server confirms them: `useApiData().mutate` (drops any load that started before it); Customize queues its saves and reloads after the last, the companion picker closes at once, and wish/bounty rewards celebrate on tap with the server's numbers settling after. Prestige is the exception - it waits.
- App: on Home, tapping the companion's **name** (with its swap chip) opens the companion picker (`app/src/components/companion-sheet.tsx`, an in-screen bottom sheet) - it only picks *which* companion. The **Customize** button beside it opens `app/src/app/customize.tsx` (a full page), where looks, habitat and trinkets are chosen. Each companion remembers its last look (`companion_looks` preference); `PUT /api/companions/active` without `variant_id` restores it.
- Names: companions can be renamed on Customize (pencil by the name; `companion_names` preference, `PUT /api/companions/{id}/name`, max 16 chars, blank = back to the default). The YAML `name` is the **species**; anything shown to the user uses `display_name()` / `display_names()` (`core/companions.py`) - the API's `name` is the display name and `species` the YAML one. Expedition reports keep the name they were written with.
- Cosmetic unlocks (`core/unlocks.py`): skins and auras share one rule - `bond_level`, `prestige`, `seal` (+ `player_level` for auras), all given must be met. Skins read their own companion; auras are account-wide (any one companion meeting the rule will do). With `prestige`, `bond_level` counts in the climb after that prestige (`BondInfo.level`), so prestige skins (Prestige 1 + Bond 5 on the ladder; Prestige 1 + Bond 10 is kept for a later end-game cosmetic) are earned on the way back up, not the moment you prestige. Views carry the raw fields plus `unlock_label` ("Prestige 1", "Lone Wolf seal"), which the app shows as-is. Seal progress is expensive, so it's read only when a skin or aura names a seal (`completed_seals`, or `LazySeals` inside `current_state`). Seal-gated skins don't count toward `skins` objectives and get no Bond-up popup.
- Animated skins: a skin's `animate:` list of effects from a fixed menu (`core/skin_effects.py`: pulse, cycle, shimmer, flash, flicker, hue), keyed by sheet colors like `colors`. The app turns them into a palette per tick (`app/src/lib/skin-animation.ts`, 15fps); only colors change, so `PixelSprite` builds its paths from the rows alone and only the frame on show gets the live palette. Guide: `docs/guides/companions.md`.
- Auras (`core/auras.py`, `content/auras/auras.yaml`, guide `docs/guides/auras.md`): data naming a `kind` the app draws (`AURA_KINDS` in both `core/auras.py` and `app/src/lib/auras.ts`; a drawer returns back/front pixels in sprite coordinates, rendered by `companion-aura.tsx`). Over-the-head effects use the companion's `head: [x, y]` (companion.yaml, sent with the sprite assets), not the sprite's middle - most companions face sideways. Account-wide; each companion wears one (`companion_auras` preference, `PUT /api/companions/{id}/aura`, null takes it off). `<Companion aura>` draws it - only Home and Customize pass one. Customize picks them from an "Aura" row between Skins and Habitats that opens `app/src/components/aura-sheet.tsx` (a half-height sheet; opening it scrolls the preview back into view, so tries show above it). One clock (`useClock` in `companion.tsx`) drives skin and aura together.
- Habitats (the scene a companion lives in): pure data in `content/habitats/habitats.yaml` - sky gradient, glow, stars, and `decor` from a small set the app knows how to draw (`skyline`, `traveler`, `motes`, `snow`, `lights`, `rain`, `bloom`, plus `window_colors` and `traveler_scale`; adding a new kind means code in `app/src/components/habitat-scene.tsx` + `DECOR` in `core/habitats.py`). Unlock by **player level**; per companion (`companion_habitats` preference, `PUT /api/companions/{id}/habitat`). The first level-1 habitat is the default.
- **Player XP = one-time goal completions** (the tracker). **Bond = repeatable play**: every completed run of a tracked PvE activity earns Bond for whichever companion was equipped *when the run happened* (`companion_equips` timeline), plus claimed bounty rewards and granted wishes. Completions do NOT feed Bond (no double-dipping).
- Bond per run = category base XP × bonuses (solo, deathless, first-this-week, personal best; joined-midway halves) × the equipped companion's strongest matching **trait**. Traits replaced the old perks, but the API and run tags still say `perk`. Traits boost Bond only, never player XP. Rules and curve in `content/bond/bond.yaml`. Only runs after `tracking_started_at` earn Bond; earlier runs still set personal-best times.
- Traits (`core/traits.py`, `traits:` in companion.yaml; design: `docs/other/traits-design.md`): small rules, "when `hook`, if `when` conditions, then `effect`", from fixed menus (`CONDITIONS`, `EFFECTS`) the loader validates. Only the `run` hook exists so far (`bond_multiplier`). The first trait is the signature (its `loves` is the picker chip, its `icon` - from `TRAIT_ICONS` - heads its card on Customize); later ones unlock by `min_bond` (highest Bond ever) or `prestige`, and only boost runs from after they unlocked (`_BondClock` in `core/bond.py`). At most one trait applies per run, the strongest. Conditions can read streaks, failed attempts and local time (`LL_TIMEZONE`), so `run_awards` walks failed runs too. Playstyle conditions (`precision_share`, `melee_share`, `ability_share`) read the run's PGCR kill breakdown (`activity_runs.pgcr_stats`), so sync fetches PGCRs for every post-tracking Bond run (`bond_run_filter`), not just catalog ones. The YAML key is `hook:`, never `on:` (YAML parses a bare `on` as true).
- Expedition **specialty** is its own companion.yaml field (`specialty: [dungeon]`, or `any` for an all-rounder), separate from traits.
- Weekly bounties: `content/bounties/bounties.yaml`. A seeded-random set per Destiny week (Tue 17:00 UTC), so only claims are stored. Progress counts this week's completed runs by activity mode or catalog content.
- Wishes (the daily mechanic): `content/wishes/wishes.yaml`. The companion has one wish at a time; granting it (small Bond, ~40-60) makes the next one immediately, up to `daily_limit` (7) a day; the chain restarts at the daily reset (17:00 UTC). The app draws the day as a constellation (`app/src/components/wish-constellation.tsx`, one star per wish, left to right) that fills in as wishes are granted. Wish N is a seeded pick by (day, N), never the same twice in a row; only grants are stored (`wish_claims`). A wish only counts runs that *finished* after it was made (`period + time_played`), so one session can't fulfil a whole chain.
- Expeditions: `content/expeditions/expeditions.yaml`, logic in `core/expeditions.py`. Benched companions (never the equipped one) go on a daily board of offers (seeded by day; destinations = content you'd completed by that day's reset). Success chance = type base + the type's `fireteam_bonus` curve for the team size × the team's average Bond weight + specialties (`specialty:` in companion.yaml; `any` = generalist; at most 2 count) + the best 2 friend pairs, capped per type, rolled and stored with the report **at send**, revealed only once back. Return time is derived: real time minus `run_speedup_minutes` per tracked run since sending, capped at `max_speedup`. Away companions can't be equipped (`away_until`); once back they're free even before the report is collected. Bond credits to every companion on it when **collected**; the report's "Bond up" block shows who levelled (`bond_ups` in the collect response, marked seen by `settle_report_bond_ups` in `core/celebrations.py`), so they get no popup each.
- Fireteam friendship (`friendship:` in expeditions.yaml, logic in `core/expeditions.py`): a pair's friendship = collected expeditions they shared (wipes count), derived, never stored. Tiers add to the success chance (rolled at send) and a line to the report (`pairs:` holds hand-written duo lines, `{a}`/`{b}` in their listed order). App: `app/src/components/friendship.tsx` - bench chip + odds row on the send screen, a tier-up strip in the report card, "Best friend" on Customize; companions say `friend_away` lines while their friend is out.
- Raids (`raid:` + `raids:` in expeditions.yaml, logic in `core/expeditions.py`, guide: `docs/guides/expeditions.md`): our own end-game expeditions, not D2's, with no catalog content behind them. One per Destiny week in its own slot (`RAID_SLOT`, beside the daily board), stored as an ordinary expedition with `day_start` = the week's reset, so the (day_start, slot) constraint allows one a week. Unlocks at player level `raid.unlock_level`. Up to 6 companions; the raid's `favors` are its specialty categories. Still one success roll at send; a wipe picks the encounter by `difficulty`, and how far they got is stored in `expeditions.raid`. A wipe pays more the further they got; loot only on a full clear. A boss's name is `null` in the API ("???") until a fireteam has reached it. App: `app/src/components/raid.tsx` (the card on the Expeditions tab, the report's scene + encounter rows) and `raid-send.tsx` (the send sheet's raid layout: header, encounter map, six-seat row, odds bar; the bench is the shared one in `app/expedition.tsx`). Only the encounter that decided a raid gets a report line, so only the last encounter can have `cleared` lines.
- Companions talk: speech-bubble lines live in `content/companions/lines.yaml` (shared) + `lines:` in each `companion.yaml`; the app picks what to say (`app/src/lib/companion-chatter.ts`) from recent runs (`/api/bond/log` `tags`), completions and the current wish.
- Prestige (`core/bond.py`): at max Bond a companion can be prestiged from Customize - its hearts start over at Bond 1. The only stored part is a `companion_prestiges` row per prestige; the level is `bond_for_xp(total - prestiges × max climb)`, so Bond earned at max carries over. `BondInfo.best_level` (highest ever) is what skins and expedition odds use, so prestiging never takes anything away. Bond-up celebrations track each prestige round separately (`engram#1`).
- Trinkets (`core/trinkets.py`, `content/trinkets/` - YAML + one PNG per trinket, see its README): collectibles with rarities. Expeditions roll for one **at send** (stored in `expeditions.loot`; drop chance and `rarity_boost` per type, specialists find rarer ones, bad-luck protection for the top rarity), reveal its rarity on return and the trinket when collected. **Level gifts** (`gift_level:`) are trinkets that never drop: yours on reaching that player level, shown in the level-up popup (`trinkets_gifted`). What you own is derived - collected expeditions plus gifts reached (`owned_trinkets()`; use it, not `found_trinkets()`, wherever ownership matters), never stored. Shown on the Collections page (`app/src/app/trinkets.tsx`) and in the habitat: each companion displays one (`companion_displays` preference, right spot), two once prestiged. Rare-and-up trinkets have an **ability** (`ability:` in trinkets.yaml; menus `ABILITY_EFFECTS` (numeric), `FLAG_EFFECTS`, `RARITY_FLOOR`): an expedition bonus (odds, loot chance, rarity, shorter trip, salvage, comms relay, new stock, rarity floor, honorary specialist, friendship bracelet; Exotic-only rewind (`second_chance`: a "rewind" odds piece, one roll - a roll in that slice is a clear the rewind saved) and echo (the strongest other trinket counts twice, `_echo_target`)) that works while a companion *on the fireteam* displays it, applied at send (`trip_for` / `carried_trinkets` / `combine` in `core/expeditions.py`) and stored with the outcome - so no display history is needed. Abilities can have `when:` conditions (`TRIP_CONDITIONS`, read from a `TripContext` built at send; conditional ones may reach the next rarity's ceiling, `CONDITIONAL_CEILING`) or grow with `stacks:` (`TRIP_COUNTS`), never both; an inactive one is still returned (`active: false`) so the send screen can show it dimmed. `after_wipe` only reads collected reports, so the odds never leak an outcome that's still out. Comms relay is the one stored extra (`expeditions.speedup`, read by `returns_at`). Abilities never touch Bond. Design: `docs/other/rewards-design.md`. Content editing: the Trinket Sheet artifact, synced by `spike/sheets/trinket_sheet.py` (gitignored).
- Triumphs (`core/triumphs.py`, `content/triumphs/seals.yaml` - its header lists the objective types): **seals** made of **objectives**; each seal's emblem is a pixel crest (`app/src/components/ui/seal-emblem.tsx` draws the shield) around 15x15 art from `content/triumphs/icons.yaml` (`.`/`x` dim/`X` full), which the API sends as `art` - so new icons need no app update; complete every objective and the seal's **title** can be worn (`title` preference, `PUT /api/triumphs/title`), shown under your name on the Home banner. Progress is derived from history (pre-tracking completions count) - never stored. A `seals` objective counts only seals without one of their own (no loops; `seal_views` does ordinary seals first), and objectives naming separately loaded things (catalog goals, friendship tiers, the daily wish limit, the roster) are checked at startup by `check_objectives`. Completed seals celebrate once (`seals` in the celebration seen-markers). App: the Triumphs tab (`app/src/app/(tabs)/triumphs/` - seals, a personal-records placeholder, a Collections peek; `seal/[id].tsx` is a seal's page). Design: `docs/other/triumphs-design.md`.
- **Pricing:** every XP and Bond value follows the rules in `docs/other/balance.md` (XP: difficulty ladder 10/25/50/100/200; Bond: 2 per minute of typical play, with wishes, bounties and expeditions priced off that). `tests/test_pricing.py` enforces them - price new content from the doc's cheat sheet, and if the test fails its message gives the right value.
- Bond, like XP, is derived - never stored. Non-catalog config (bond, bounties, wishes, companions) lives in subfolders because the catalog loader rejects unknown keys in `content/*.yaml`.

## Common Commands

```bash
# Backend (from repo root)
.venv\Scripts\uvicorn lightlings.web.app:app --host 0.0.0.0 --port 8000
.venv\Scripts\python -m lightlings auth      # link a Bungie account (paste the redirect URL)
.venv\Scripts\python -m lightlings sync      # manual sync (also runs every 15 min in the server)
.venv\Scripts\python -m lightlings progress  # completion table + XP
.venv\Scripts\python -m pytest
.venv\Scripts\ruff check .
uvx semgrep scan --metrics off --error --config .semgrep/lightlings.yml --config p/python --config p/fastapi --config p/typescript --config p/react --config p/secrets --config p/dockerfile --config p/owasp-top-ten .   # security scan; CI runs the same, custom rules live in .semgrep/
# Dependencies: edit lightlings/requirements.in, never requirements.txt (pinned + hashed), then:
uv pip compile lightlings/requirements.in --universal --python-version 3.12 --generate-hashes -o lightlings/requirements.txt

# Adding a column / changing the schema (Alembic; migrations live in core/db/migrations/versions/)
#   1. edit the model in core/db/models.py
#   2. autogenerate (compares the models with a throwaway DB at head - never opens the real one;
#      refuses to write a file when nothing changed):
.venv\Scripts\python -m lightlings revision "add expedition notes"
#      (hosted mode's shared.sqlite has its own history: add --shared; models in core/db/shared.py)
#   3. read the new versions/NNNN_*.py - autogenerate misses renames (it sees drop + add) and data changes
#   4. it runs on the next startup (init_db). tests/test_db.py fails if a model change has no migration.

# Demo mode - a fake account in data/demo.sqlite; real data is never touched
.venv\Scripts\python -m lightlings --demo demo        # wipe + re-seed the demo
.venv\Scripts\python -m lightlings --demo serve       # run the API on demo data
.venv\Scripts\python -m lightlings --demo simulate lost-sector-master [--fireteam] [--deaths N] [--days-ago D] [--joined-midway] [--time SECS] [--activity ls-perdition]
# simulate kinds: lost-sector, lost-sector-master, mission, mission-legendary, exotic, solo-op, dungeon, crucible
.venv\Scripts\python -m lightlings --demo return-expeditions   # bring every expedition home now
.venv\Scripts\python -m lightlings history-mode [full|fresh]   # show or set whether Destiny history counts
.venv\Scripts\python -m lightlings [--demo] reset-board      # today's board offers and this week's raid sendable again (history kept)
.venv\Scripts\python -m lightlings --demo grant-bond engram [--xp N]   # default: exactly enough for max Bond (to try Prestige)
# Guards: seeding refuses unless the DB file is demo.sqlite; simulate refuses unless the
# linked account is the demo account (membership id 0). Sync is disabled for the demo account.
# Demo panel: http://<server>:8000/demo while serving demo.sqlite - buttons for all of the above
# plus manual goal checks and history mode (web/routers/demo.py + web/demo_panel.html; self-host
# only, 404 on any other database; asks for LL_API_TOKEN if one is set)

# App (from app/)
npx expo start --clear          # scan QR with iPhone camera; Expo Go must be signed in to the same Expo account
npx tsc --noEmit                # typecheck (CI runs this too - keep it at zero errors)
npx expo install <package>      # never npm install directly - resolves SDK-compatible versions
npx eas-cli@latest build --platform ios --profile production    # TestFlight build (API URL from eas.json env)
npx eas-cli@latest submit --platform ios --profile production   # upload the latest build to App Store Connect
npx eas-cli@latest update --channel production --environment production --message "..."   # JS-only fix over the air (builds with the same app.json version)
# Native change (new native package, SDK upgrade, plugin, icon/splash)? Bump app.json `version` BEFORE building, or an update could reach builds without that native code. Details: docs/release-process.md
```

Swagger UI: `http://localhost:8000/docs`

## Code Style

### Comments (Python and app)
- **Only comment when it's truly needed**: a non-obvious *why*, a gotcha, a workaround, or a constraint the code can't express. Don't narrate what the code does, restate a name, or label sections.
- **Single-line by default.** Use a multi-line comment only when the reason can't fit in one line. Never use a comment block where a clearer name would do.
- Applies to new and changed code. Don't rewrite existing comments unless you're already editing that code.

### Python
- **Prefer `#` comments over docstrings.**
- Type hints, modern syntax (`X | None`, `dict[...]`); Ruff enforces `E, W, F, I, UP, B, SIM` (pinned in `pyproject.toml`).
- Store datetimes as **naive UTC** via `db.base.utcnow()`; API schemas serialize them with a `Z` suffix (`UtcDatetime`).
- Sessions don't autoflush — `db.flush()` before querying rows added in the same session.

### App
- Follow `app/AGENTS.md`: check the SDK 58 docs before using Expo APIs; don't trust memory.
- `EXPO_PUBLIC_*` values are embedded in the app in plain text — never put the API token there.

## Environment Variables

`.env` at the repo root (gitignored; see `.env.example`):
- `LL_BUNGIE_API_KEY`, `LL_BUNGIE_CLIENT_ID`, `LL_BUNGIE_CLIENT_SECRET` — Bungie app (Confidential, for refresh tokens)
- `LL_API_TOKEN` — bearer token the app must send; unset = auth disabled (local dev only)
- `LL_SYNC_INTERVAL_MINUTES` — background sync interval, 0 disables (default 15)
- `LL_INSTANT_EXPEDITIONS` — `1` makes expeditions return the moment they're sent (for testing; trips are backdated, outcomes unchanged)
- `LL_TIMEZONE` — fallback IANA time zone (e.g. `America/Chicago`) for trait conditions like "runs after 10pm"; default UTC. The app sends the phone's zone on launch (`PUT /api/settings/timezone`, the `timezone` preference), which wins - `player_zone()` in `core/bond.py`. Resets stay in UTC.
- `LL_DB`, `LL_LOG_DIR`, `LL_CONTENT_DIR` — path overrides
- `LL_MIN_APP_VERSION`, `LL_APP_UPDATE_URL` — apps older than the minimum (they send `X-App-Version`, app.json's version) get `426 update_required` on every request (`web/app_version.py`; no header = not the app, let through) and the app's "Time for an update" screen, whose button opens the URL (TestFlight link now, App Store later). Unset = no check. App side: `app/src/lib/app-version.ts`, screens in `app/src/components/app-gates.tsx`, shown by the root layout in place of the navigator - also "Can't reach Lightlings", but only when the server doesn't answer (or 5xx) at launch; mid-session it's each screen's own error.
- `LL_TOKEN_KEY` — Fernet key(s), comma-separated for rotation, that encrypt the Bungie tokens at rest (`EncryptedText` in `core/db/crypto.py`, stored as `enc:v1:...`). Optional for self-host (unset = plaintext; plaintext rows still read and get encrypted on the next token write); a token no key can decrypt reads as `None`, which means "sign in again".
- `LL_MODE` — `selfhost` (default) or `hosted` (multi-user, in progress: `docs/hosting-review.md` Phase B). Hosted keeps `shared.sqlite` (users, sessions; `core/db/shared.py`) and `users/<id>.sqlite` under `LL_DATA_DIR`, resolves the bearer token as a session (`core/sessions.py`), turns Swagger off, and refuses to start without `LL_BUNGIE_CLIENT_SECRET` and `LL_TOKEN_KEY` or with `LL_INSTANT_EXPEDITIONS` on (`AppConfig.startup_problems`). User ids come only from `new_user_id()`; `core/db/users.py` is the one place an id becomes a path.
  Sign-in (`core/signin.py`, `web/routers/auth.py`, hosted only): `/auth/start?challenge=` (SHA-256 of an app-held verifier) -> Bungie -> `/auth/callback` finds or creates the user by **Bungie.net** id and deep-links a 60-second login code to `LL_APP_SCHEME://auth?code=` (or `?error=`) -> `POST /auth/exchange {code, verifier}` returns the session token. Plus `/auth/signout`, `/auth/signout-all`. Hosted sign-in never wipes (`save_signed_in_account`): a different Destiny membership is stored as `pending_destiny_membership_id` and sync keeps the current one; only the self-host CLI `auth` wipes on an account switch. uvicorn's access log drops `/auth/*` lines.
  App side: `app/src/lib/session.ts` (token in SecureStore, auth status store), `app/src/lib/auth.ts` (verifier/challenge, `openAuthSessionAsync`), `app/src/app/sign-in.tsx` behind `Stack.Protected` in the root layout. On first launch with no token the app reads `mode` from `/api/health`: self-host skips sign-in. A 401 on a session token signs out. `EXPO_PUBLIC_AUTH_SCHEME` must match `LL_APP_SCHEME`.
  App Review sign-in (`review_signin` in `core/signin.py`, `POST /auth/review {code}`, 404 unless `LL_REVIEW_CODE` is set; 24+ chars or hosted won't start): the welcome screen's "Have a review code?" opens an iOS prompt, and the right code returns a session for one shared User with `bungie_membership_id` 0, seeded by `seed_review_account()` (`core/demo.py`) on first use and again after Delete account. Sync is disabled for it like any demo account, and hosted background sync skips it. The code goes in App Store Connect's review notes (Test Information for TestFlight, App Review Information for the store).
  Sync is split in two (`core/sync.py`): `begin_sync()` validates, claims the user's sync (one per user, plus the DB "running" row for other processes) and writes the run row; `continue_sync()` does the Bungie work. `run_sync()` is both in a row (CLI, self-host scheduler, tests). `POST /api/sync` (`core/sync_worker.py`) answers at once with the run (202 if it started; a running sync or one that finished <60s ago comes back instead) and finishes on a worker pool; the app polls `GET /api/sync/runs/{id}` (`app/src/lib/sync.ts`), whose counts update as it goes and which carries `error_code`. Hosted background sync (`core/hosted_sync.py`): a one-minute tick reads due users from `shared.sqlite` (`next_sync_at`, booked before running), tiers by `last_seen_at` (day: every `LL_SYNC_INTERVAL_MINUTES`, week: hourly, month: daily, older: paused), 4 background workers; a dead Bungie login sets `reauth_required_at` until they sign in again. Hosted logs go to stdout only (no log file) and each line carries `[user]`, the first 8 characters of the current user id (`_UserTag` in `core/logging_config.py`). Every Bungie call goes through one process-wide token bucket (`LL_BUNGIE_RATE`, default 10/s; background syncs only spend its top half) and a shared `requests.Session`.
  Account deletion (`core/account_deletion.py`, `DELETE /auth/account`): marks the user deleted and ends their sessions in the request, then in the background waits for any sync of theirs, deletes `users/<id>.sqlite` (+ `-wal`, `-shm`, `pre-*` snapshots) after `forget_database()` drops the cached engine, and deletes the row. A daily job finishes stuck deletions and deletes accounts unopened for 365 days. The app's Delete account is in Settings > Account (`app/src/app/settings/account.tsx`), with its sheet in `app/src/components/delete-account-sheet.tsx`.
  Production (`deploy/`, see its README; plan in `docs/hosting-plan.md` "Hosting setup"): a DigitalOcean Droplet at `api.lightlings.app` running `deploy/docker-compose.yml` from `/opt/lightlings` - the image, Caddy (HTTPS; no access log, since `/auth/*` query strings carry codes), Litestream (`shared.sqlite` -> R2) and a `backup` job (each changed user file -> R2 `snapshots/users/<id>/` every 6 hours; a bucket rule expires them after 30 days, so deleted accounts leave the backups by then). `deploy.sh <sha|latest>` deploys with a health check and rollback (hosted `/api/health` answers 503 when any check fails, self-host always 200; UptimeRobot watches it for `"ok":true`); GitHub's `Deploy` workflow can only run that. The production Bungie app is separate from the dev one (one redirect URL each). `deploy/**` is LF-only (`.gitattributes`) and kept out of the image.

`app/.env.local`: `EXPO_PUBLIC_API_URL` — backend URL as seen from the phone (the PC's LAN IP).

## Gotchas

- **Schema changes go through Alembic** (`core/db/migrate.py`, see "Adding a column" above). `init_db()` runs `upgrade head` on every start, in one transaction: a migration that fails, or leaves a broken foreign key, rolls back and the file is untouched. Things to know:
  - A database from before migrations (tables but no `alembic_version`) is refused, not converted: move it aside and start fresh.
  - SQLite can't alter most things in place, so migrations use batch mode (copy the table, drop the original). Foreign keys are off on the migration connection for that reason and checked afterwards (`PRAGMA foreign_key_check`). Keep constraints named - `Base.metadata` has a naming convention, so new ones are automatically.
  - No downgrades. Add tables and nullable columns freely; removing or renaming waits a release (docs/hosting-review.md B7).
  - Never use `Base.metadata.drop_all()` to wipe a database - it leaves `alembic_version` behind and the next start thinks the empty file is up to date. Use `reset_db()`.
  - **A migration must not lose data that can't be rebuilt.** Only `activity_runs` and `characters` can be dropped and resynced losslessly. `record_states` can't: Bungie has no completion dates, so `first_completed_at` / `completed_before_tracking` exist only here, and a resync redates every triumph to the resync and treats them as new. `completions` is rebuildable by the matcher (except `seen_at`, which only controls celebrations). Player choices - `manual_checks`, bounty/wish claims, `expeditions`, `companion_prestiges`, `companion_equips`, `preferences` - and `bungie_account.tracking_started_at` can't be rebuilt at all.
- **Every database access needs a user context** (`core/db/context.py`, docs/hosting-review.md B1). There is no default database: `session_scope()` / `get_engine()` raise `NoUserContext` outside `user_context(user_id)`. Self-host has one user, `LOCAL_USER`, registered at startup (`use_local_database()`); the web dependency (`web/deps.py`, attached per `include_router` in `web/app.py` - a new router goes in that list), the scheduler job and the CLI each enter it. Things to know:
  - Nothing happens on import: the engine, the log directory and `.env` are set up by `create_app()`, the CLI's `main()` and `tests/conftest.py`. `LL_DB` is read at startup.
  - The web dependency is `async` on purpose - a contextvar set in a sync dependency never reaches the endpoint. New threads start with no user; wrap their work in `user_context`.
  - Tests run inside the local user's context (conftest). Starlette's `TestClient` copies the caller's context into the app, so to prove something fails without a user, call it from a fresh thread (see `tests/test_db.py`).
  - Engines use `NullPool` (no idle connections held per user); the WAL / `foreign_keys` pragmas are set by the engine factory.
- **Linking a different Bungie account wipes the previous account's data** (raw facts, completions, manual checks).
- Bungie API quirks found so far:
  - Triumph names are flavor text — map hashes by hand in the catalog YAML.
  - Newer dungeons' triumphs are character-scoped; the matcher checks profile + every character.
  - The same activity instance can appear under two characters — `activity_runs` is keyed `(instance_id, character_id)`.
  - `GetProfile` omits deleted characters; `GetHistoricalStatsForAccount` lists them.
  - Bungie occasionally returns Cloudflare 52x errors; these are retried.
- Expo CLI's browser login crashes on Windows (unquoted `&` in `cmd /c start`) — use `npx expo login --no-browser`.
- **Expo Go's floating Tools button swallows taps on iPhone** — even with its cog hidden or elsewhere on screen, its overlay ate touches in the bottom-right corner (the Triumphs tab, the trinket sheet's Equip/Remove: only the buttons' left edges worked; the browser was fine). Turn it off in the Expo Go dev menu (shake, or `m` in the terminal). It isn't in real builds. If a button "only works at its edge" on the phone, check this first.
