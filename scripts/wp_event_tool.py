#!/usr/bin/env python3
"""Create/delete a WordPress (The Events Calendar) event directly, without Discord.

Talks straight to the WordPress REST API using the same WP_SITE1_*/WP_SITE2_*
env vars as the bot (see .env.sample), so it exercises the real create/delete
HTTP calls for manual verification — no Discord bot, guild, or channel needed.

Examples:
    # Create an event on every configured site, print ids/urls, wait for
    # Enter, then delete it again on every site it was created on.
    uv run python -m scripts.wp_event_tool smoke

    # Create only, leave it up for manual inspection.
    uv run python -m scripts.wp_event_tool create --title "Test" \\
        --start "2025-01-01 10:00:00" --end "2025-01-01 12:00:00"

    # Delete a specific event id on a specific site.
    uv run python -m scripts.wp_event_tool delete --site site1 --id 123
"""

import argparse
import asyncio
import datetime
import sys

import dotenv

from bot.wordpress import BotException, load_sites_from_env


def _default_window() -> tuple[str, str]:
    now = datetime.datetime.now()
    start = now.strftime(r"%Y-%m-%d") + " 16:00:00"
    end = now.strftime(r"%Y-%m-%d") + " 18:00:00"
    return start, end


async def cmd_create(args: argparse.Namespace) -> int:
    wordpress = load_sites_from_env(verbose=args.verbose)
    site_keys = [args.site] if args.site else wordpress.site_keys
    for key in site_keys:
        if key not in wordpress.sites:
            print(f"Unknown site {key!r}; configured sites: {wordpress.site_keys}", file=sys.stderr)
            return 1

    if args.site:
        wp = wordpress.sites[args.site]
        try:
            event = await wp.create_calendar_event(
                title=args.title,
                start_date=args.start,
                end_date=args.end,
                description=args.description,
                location=wordpress.venues[args.site],
                status=args.status,
            )
        except BotException as exc:
            print(f"[{args.site}] failed to create event: {exc}", file=sys.stderr)
            return 1
        print(f"[{args.site}] created event id={event.id} url={event.url}")
        return 0

    result = await wordpress.create_calendar_event(
        title=args.title,
        start_date=args.start,
        end_date=args.end,
        description=args.description,
        status=args.status,
    )
    for key, event in result.events.items():
        print(f"[{key}] created event id={event.id} url={event.url}")
    for key, error in result.failures.items():
        print(f"[{key}] failed to create event: {error}", file=sys.stderr)
    return 1 if result.failures else 0


async def cmd_delete(args: argparse.Namespace) -> int:
    wordpress = load_sites_from_env(verbose=args.verbose)
    if args.site not in wordpress.sites:
        print(f"Unknown site {args.site!r}; configured sites: {wordpress.site_keys}", file=sys.stderr)
        return 1

    wp = wordpress.sites[args.site]
    try:
        await wp.delete_calendar_event(args.id)
    except BotException as exc:
        print(f"[{args.site}] failed to delete event {args.id}: {exc}", file=sys.stderr)
        return 1
    print(f"[{args.site}] deleted event id={args.id}")
    return 0


async def cmd_smoke(args: argparse.Namespace) -> int:
    """Create an event on every configured site, then delete it again.

    Useful as a quick end-to-end check that credentials/venue ids are correct,
    without going anywhere near Discord.
    """
    wordpress = load_sites_from_env(verbose=args.verbose)
    result = await wordpress.create_calendar_event(
        title=args.title,
        start_date=args.start,
        end_date=args.end,
        description=args.description,
        status=args.status,
    )
    for key, event in result.events.items():
        print(f"[{key}] created event id={event.id} url={event.url}")
    for key, exc in result.failures.items():
        print(f"[{key}] failed to create event: {exc}", file=sys.stderr)

    if not result.events:
        return 1

    if not args.yes:
        input("press enter to delete the event(s) again...")

    delete_result = await wordpress.delete_calendar_event(
        {key: event.id for key, event in result.events.items()}
    )
    for key in delete_result.succeeded:
        print(f"[{key}] deleted event")
    for key, exc in delete_result.failures.items():
        print(f"[{key}] failed to delete event: {exc}", file=sys.stderr)

    return 1 if result.failures or delete_result.failures else 0


def build_parser() -> argparse.ArgumentParser:
    default_start, default_end = _default_window()

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verbose", action="store_true", help="Log the raw HTTP requests/responses.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_event_fields(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--title", default="Test Event", help="Event title.")
        sub.add_argument("--start", default=default_start, help="Start date, e.g. '2025-01-01 16:00:00'.")
        sub.add_argument("--end", default=default_end, help="End date, e.g. '2025-01-01 18:00:00'.")
        sub.add_argument("--description", default="This is a test event.", help="Event description.")
        sub.add_argument("--status", default="publish", help="Event status (default: publish).")

    create = subparsers.add_parser("create", help="Create an event (default: on every configured site).")
    add_event_fields(create)
    create.add_argument("--site", help="Only create on this site key (e.g. site1). Default: all sites.")
    create.set_defaults(func=cmd_create)

    delete = subparsers.add_parser("delete", help="Delete an event by id on one site.")
    delete.add_argument("--site", required=True, help="Site key to delete on (e.g. site1).")
    delete.add_argument("--id", type=int, required=True, help="WordPress event id to delete.")
    delete.set_defaults(func=cmd_delete)

    smoke = subparsers.add_parser("smoke", help="Create then delete an event on every configured site.")
    add_event_fields(smoke)
    smoke.add_argument("--yes", action="store_true", help="Skip the confirmation prompt before deleting.")
    smoke.set_defaults(func=cmd_smoke)

    return parser


def main() -> None:
    dotenv.load_dotenv(verbose=True)
    parser = build_parser()
    args = parser.parse_args()
    exit_code = asyncio.run(args.func(args))
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
