import argparse
import logging
import secrets
import sys
import webbrowser
from pathlib import Path

from lightlings.core.bond import load_bond_rules
from lightlings.core.bounties import load_bounties
from lightlings.core.bungie_auth import (
    get_bungie_client,
    link_account,
    parse_redirect,
)
from lightlings.core.catalog import load_catalog
from lightlings.core.companions import load_companions
from lightlings.core.config import load_config, load_env_file
from lightlings.core.db import (
    LOCAL_USER,
    Completion,
    Content,
    PreMigrationDatabaseError,
    init_db,
    session_scope,
    use_local_database,
    user_context,
)
from lightlings.core.db.account import get_account
from lightlings.core.db.migrate import MIGRATIONS_DIR, SHARED_MIGRATIONS_DIR, make_revision
from lightlings.core.demo import (
    SIM_KINDS,
    DemoError,
    demo_summary,
    grant_bond,
    is_demo_account,
    return_expeditions,
    seed_demo,
    simulate_run,
)
from lightlings.core.habitats import load_habitats
from lightlings.core.history import HistoryModeError, history_mode, set_history_mode
from lightlings.core.integrations.bungie_client import (
    COMPONENT_CHARACTERS,
    COMPONENT_PROFILES,
    BungieAPIError,
    BungieAuthError,
)
from lightlings.core.logging_config import setup_logging
from lightlings.core.matcher import HISTORY_MODES, MatchResult, run_matcher, set_manual_check
from lightlings.core.sync import (
    SyncDisabledError,
    SyncInProgressError,
    run_sync,
)
from lightlings.core.triumphs import load_seals

logger = logging.getLogger(__name__)

# Works anywhere on the command line (`--demo simulate ...` or `simulate ... --demo`)
DEMO_FLAG = "--demo"
RELINK_HINT = "Run: python -m lightlings auth"
DEMO_DB = Path("data") / "demo.sqlite"


def _demo_url() -> str:
    DEMO_DB.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DEMO_DB.resolve()}"


def cmd_catalog(_args: argparse.Namespace) -> None:
    stats = load_catalog()

    logger.info(f"Content items: {stats.content}, goals: {stats.goals}")
    if stats.orphaned_content or stats.orphaned_goals:
        logger.warning(
            f"Orphaned rows - content: {stats.orphaned_content}, goals: {stats.orphaned_goals}"
        )
    _print_match(run_matcher())


def _print_match(result: MatchResult) -> None:
    for goal_id in result.added:
        print(f"  + {goal_id}")
    for goal_id in result.removed:
        print(f"  - {goal_id}")
    for goal_id in result.updated:
        print(f"  ~ {goal_id}")


def cmd_check(args: argparse.Namespace, checked: bool = True) -> None:
    try:
        _print_match(set_manual_check(args.goal_id, checked))
    except KeyError as exc:
        sys.exit(str(exc))


def cmd_uncheck(args: argparse.Namespace) -> None:
    cmd_check(args, checked=False)


def cmd_progress(_args: argparse.Namespace) -> None:
    with session_scope() as db:
        completions = {c.goal_id: c for c in db.query(Completion).all()}
        contents = db.query(Content).order_by(Content.kind, Content.sort_order).all()

        total_xp = 0
        for content in contents:
            cells = []
            for goal in content.goals:
                completion = completions.get(goal.id)
                if completion is None:
                    mark = "."
                elif completion.implied_by:
                    mark = "i"  # implied by a higher rung
                elif completion.source == "manual":
                    mark = "m"
                else:
                    mark = "X"
                if completion is not None:
                    total_xp += goal.xp
                cells.append(f"{goal.variant}={mark}")
            print(f"{content.name:<22} {'  '.join(cells)}")

    print(f"\nX verified  i implied  m manual  . not done      Total XP: {total_xp}")


def cmd_history_mode(args: argparse.Namespace) -> None:
    if args.mode is None:
        print(f"History mode: {history_mode() or 'not chosen yet (counts as full)'}")
        return
    load_catalog()
    load_companions()
    load_habitats()
    load_seals()
    try:
        _print_match(set_history_mode(args.mode))
    except HistoryModeError as exc:
        sys.exit(str(exc))
    print(f"History mode: {args.mode}")


def cmd_auth(_args: argparse.Namespace) -> None:
    client = get_bungie_client()
    if client is None:
        sys.exit("Set LL_BUNGIE_API_KEY and LL_BUNGIE_CLIENT_ID in .env first.")

    # Bungie requires an HTTPS redirect URL, so locally we let the redirect fail
    # to load and have the user paste it back instead of running an HTTPS server
    state = secrets.token_urlsafe(16)
    url = client.authorize_url(state)
    print("Opening your browser to authorize with Bungie.")
    print("After approving, you'll land on your redirect URL - it's fine if the page fails")
    print("to load. Copy the FULL URL from the address bar and paste it here.\n")
    print(url, "\n")
    webbrowser.open(url)

    redirect_url = input("Paste redirect URL: ")
    try:
        linked = link_account(client, parse_redirect(redirect_url, state))
    except BungieAPIError as exc:
        sys.exit(str(exc))

    print(f"\nLinked {linked['display_name']} (membership type {linked['membership_type']})")
    if linked["switched_accounts"]:
        print("Different account than before - cleared the previous account's synced data.")
    if not linked["refresh_tokens"]:
        print("Note: Public Bungie app - no refresh tokens, so you'll need to re-auth hourly.")


def cmd_sync(_args: argparse.Namespace) -> None:
    # Catalog and Bond rules first, so PGCR targeting reflects the current YAML
    load_catalog()
    load_bond_rules()
    try:
        result = run_sync()
    except BungieAuthError as exc:
        sys.exit(f"Sync failed: {exc}. {RELINK_HINT}")
    except (BungieAPIError, SyncInProgressError, SyncDisabledError) as exc:
        sys.exit(f"Sync failed: {exc}")

    print(f"\nSync {result.status}{' (first sync)' if result.first_sync else ''}")
    print(f"  Characters:                {result.characters}")
    print(f"  Records seen:              {result.records_seen}")
    print(f"  Records newly completed:   {result.records_newly_completed}")
    print(f"  Activities added:          {result.activities_added}")
    print(f"  PGCRs fetched:             {result.pgcrs_fetched}")
    print(f"  Goals newly completed:     {len(result.newly_completed)}")
    for goal_id in result.newly_completed:
        print(f"    + {goal_id}")
    for error in result.errors:
        print(f"  ! {error}")


def cmd_status(_args: argparse.Namespace) -> None:
    account = get_account()
    if account is None:
        sys.exit("No Bungie account linked. Run: python -m lightlings auth")

    print(f"Account:  {account.display_name}")
    print(f"Platform: membership type {account.membership_type}")
    last = account.last_synced_at
    print(f"Last synced: {f'{last:%Y-%m-%d %H:%M} UTC' if last else 'never'}")
    print(f"Access token expires:  {account.access_expires_at:%Y-%m-%d %H:%M} UTC")
    refresh = account.refresh_expires_at
    print(f"Refresh token expires: {f'{refresh:%Y-%m-%d %H:%M} UTC' if refresh else 'n/a'}")
    if is_demo_account(account):
        print("\nDemo account - no Bungie connection to test.")
        _print_demo_summary(demo_summary())
        return

    client = get_bungie_client()
    try:
        profile = client.get_profile(
            account.membership_type,
            account.destiny_membership_id,
            [COMPONENT_PROFILES, COMPONENT_CHARACTERS],
        )
    except BungieAuthError as exc:
        sys.exit(f"\nProfile fetch failed: {exc}. {RELINK_HINT}")
    except BungieAPIError as exc:
        sys.exit(f"\nProfile fetch failed: {exc}")

    characters = profile["characters"]["data"]
    print(f"\nCharacters: {len(characters)}")
    for character_id, character in characters.items():
        print(f"  {character_id}  classType={character['classType']}  light={character['light']}")


def _print_demo_summary(summary: dict) -> None:
    active = summary["active"] or {}
    print(f"\nLevel {summary['level']} · active: {active.get('companion_id')}"
          f" ({active.get('variant_id')})")
    print("Bond:      " + ", ".join(
        f"{cid} {lvl} ({summary['bond_xp'][cid]} xp)" for cid, lvl in summary["bonds"].items()
    ))
    print("Bounties:  " + ", ".join(
        f"{name} {progress}/{count}{' (claimed)' if claimed else ''}"
        for name, progress, count, claimed in summary["bounties"]
    ))


def cmd_demo(_args: argparse.Namespace) -> None:
    try:
        summary = seed_demo()
    except DemoError as exc:
        sys.exit(str(exc))
    print("Demo account seeded in data/demo.sqlite.")
    _print_demo_summary(summary)
    print("\nStart the API on it with:  python -m lightlings --demo serve")


def cmd_simulate(args: argparse.Namespace) -> None:
    load_catalog()
    load_companions()
    load_bond_rules()
    load_bounties()
    try:
        result = simulate_run(
            args.kind,
            content_id=args.activity,
            solo=not args.fireteam,
            deaths=args.deaths,
            joined_midway=args.joined_midway,
            days_ago=args.days_ago,
            time_played=args.time,
            completed=not args.incomplete,
        )
    except DemoError as exc:
        sys.exit(str(exc))

    print(f"Simulated: {result['activity']} ({args.kind}) at {result['when']:%Y-%m-%d %H:%M} UTC")
    award = result["bond_award"]
    if award:
        math = " · ".join([f"{award.base_xp} base"] + [f"{m} ×{f}" for m, f in award.modifiers])
        print(f"Bond:      +{award.xp} for {award.companion_id}  ({math})")
    else:
        print("Bond:      none (untracked, incomplete, or before tracking started)")
    for goal_id in result["completions_added"]:
        print(f"Completed: + {goal_id}  (unseen - the app will celebrate it)")
    _print_demo_summary(result)


def cmd_return_expeditions(_args: argparse.Namespace) -> None:
    try:
        count = return_expeditions()
    except DemoError as exc:
        sys.exit(str(exc))
    print(f"Brought {count} expedition{'' if count == 1 else 's'} home - collect them in the app.")


def cmd_reset_board(_args: argparse.Namespace) -> None:
    from lightlings.core.expeditions import load_expeditions, reopen_board

    load_expeditions()
    with session_scope() as db:
        count = reopen_board(db)
    print(f"Reopened today's expedition board ({count} sent today, history kept) - "
          "pull to refresh in the app.")


def cmd_grant_bond(args: argparse.Namespace) -> None:
    load_companions()
    load_bond_rules()
    try:
        xp = grant_bond(args.companion, args.xp)
    except DemoError as exc:
        sys.exit(str(exc))
    print(f"Gave {args.companion} {xp} Bond.")
    _print_demo_summary(demo_summary())


def cmd_serve(args: argparse.Namespace, database_url: str | None) -> None:
    import uvicorn

    from lightlings.web.app import StartupError, create_app

    try:
        app = create_app(database_url)
    except StartupError as exc:
        sys.exit(f"ERROR: {exc}")
    uvicorn.run(app, host=args.host, port=args.port)


def cmd_revision(args: argparse.Namespace) -> None:
    location = SHARED_MIGRATIONS_DIR if args.shared else MIGRATIONS_DIR
    path = make_revision(args.message, script_location=location)
    if path is None:
        print("No changes: the models already match the migrations. Nothing written.")
        sys.exit(1)
    print(f"Wrote {path}")
    print("Read it before committing - autogenerate misses renames and data changes.")
    print("It applies on the next startup.")


def main() -> None:
    demo = DEMO_FLAG in sys.argv
    if demo:
        sys.argv.remove(DEMO_FLAG)

    parser = argparse.ArgumentParser(
        prog="lightlings",
        epilog="Add --demo to any command to use the demo database (data/demo.sqlite).",
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("catalog", help="Load content/*.yaml into the DB (default)")
    sub.add_parser("auth", help="Link your Bungie account via OAuth")
    sub.add_parser("status", help="Show the linked account and test the tokens")
    sub.add_parser("sync", help="Pull triumphs, activity history, and PGCRs from Bungie")
    sub.add_parser("progress", help="Show completion state for every goal")
    history = sub.add_parser(
        "history-mode", help="Show or set whether your Destiny history counts (full) or not (fresh)"
    )
    history.add_argument("mode", nargs="?", choices=HISTORY_MODES)
    manual_commands = (("check", "Manually tick off a goal"), ("uncheck", "Remove a manual tick"))
    for name, help_text in manual_commands:
        cmd = sub.add_parser(name, help=help_text)
        cmd.add_argument("goal_id", help="e.g. grasp-of-avarice:solo_flawless")

    sub.add_parser("demo", help="(--demo) Wipe and re-seed the demo database")
    sim = sub.add_parser("simulate", help="(--demo) Add one fake run, as if sync found it")
    sim.add_argument("kind", choices=sorted(SIM_KINDS))
    sim.add_argument("--activity", help="catalog content id, e.g. ls-perdition (default: random)")
    sim.add_argument("--fireteam", action="store_true", help="not solo")
    sim.add_argument("--deaths", type=int, default=0)
    sim.add_argument("--joined-midway", action="store_true")
    sim.add_argument("--days-ago", type=float, default=0, help="backdate the run")
    sim.add_argument("--time", type=int, help="seconds played (for personal bests)")
    sim.add_argument("--incomplete", action="store_true", help="a run you didn't finish")
    sub.add_parser("return-expeditions", help="(--demo) Bring every expedition home now")
    sub.add_parser("reset-board", help="Make today's expedition board offers sendable again")
    grant = sub.add_parser("grant-bond", help="(--demo) Give a companion Bond (default: to max)")
    grant.add_argument("companion", help="companion id, e.g. engram")
    grant.add_argument("--xp", type=int, help="how much (default: enough to reach max Bond)")
    serve = sub.add_parser("serve", help="Run the API (add --demo for demo data)")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, default=8000)
    rev = sub.add_parser("revision", help="(dev) Write a migration for model changes")
    rev.add_argument("message", help='what changed, e.g. "add expedition notes"')
    rev.add_argument("--shared", action="store_true",
                     help="for hosted mode's shared.sqlite (core/db/shared.py) instead")
    args = parser.parse_args()

    load_env_file()
    setup_logging(level=load_config().log_level)
    if args.command == "revision":
        # Before init_db(): this works on a throwaway database and must not open
        # (or try to migrate) the real one
        cmd_revision(args)
        return
    database_url = _demo_url() if demo else None
    if args.command == "serve":
        # Outside the user context below: the server's requests each set their own,
        # and one set here would leak into every request as a silent default
        cmd_serve(args, database_url)
        return

    use_local_database(database_url)
    with user_context(LOCAL_USER):
        try:
            init_db()
        except PreMigrationDatabaseError as exc:
            print(f"ERROR: {exc}")
            sys.exit(1)
        _run_command(args)


def _run_command(args: argparse.Namespace) -> None:
    commands = {
        "catalog": cmd_catalog,
        "auth": cmd_auth,
        "status": cmd_status,
        "sync": cmd_sync,
        "progress": cmd_progress,
        "check": cmd_check,
        "uncheck": cmd_uncheck,
        "history-mode": cmd_history_mode,
        "demo": cmd_demo,
        "simulate": cmd_simulate,
        "return-expeditions": cmd_return_expeditions,
        "reset-board": cmd_reset_board,
        "grant-bond": cmd_grant_bond,
    }
    commands[args.command or "catalog"](args)


if __name__ == "__main__":
    main()
