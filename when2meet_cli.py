#!/usr/bin/env python3
"""Small When2meet CLI for signing in and setting availability.

When2meet does not publish an API. This uses the same POST endpoints that the
site's JavaScript calls after a participant signs in and drags over timeslots.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import html
import re
import sys
import urllib.parse
import urllib.request
from dataclasses import dataclass
from zoneinfo import ZoneInfo


BASE_URL = "https://www.when2meet.com"


@dataclass(frozen=True)
class Slot:
    index: int
    timestamp: int
    label: str | None = None


def post_form(path: str, fields: dict[str, str]) -> str:
    data = urllib.parse.urlencode(fields).encode("utf-8")
    request = urllib.request.Request(
        f"{BASE_URL}/{path}",
        data=data,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "when2meet-cli/0.1",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace").strip()


def fetch_url(url: str) -> str:
    url = normalize_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": "when2meet-cli/0.1"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8", errors="replace")


def normalize_url(url: str) -> str:
    if "://" not in url:
        url = f"https://{url}"
    parsed = urllib.parse.urlsplit(url)
    netloc = parsed.netloc.rstrip(".")
    return urllib.parse.urlunsplit(
        (parsed.scheme or "https", netloc, parsed.path or "/", parsed.query, parsed.fragment)
    )


def event_id_from_url_or_page(url: str, page: str) -> str:
    query_match = re.search(r"\?(\d+)(?:-|$)", url)
    if query_match:
        return query_match.group(1)

    login_match = re.search(r'parameters:\s*"id=(\d+)"', page)
    if login_match:
        return login_match.group(1)

    raise ValueError("Could not find the numeric When2meet event id.")


def parse_slots(page: str) -> list[Slot]:
    slots: dict[int, Slot] = {}

    for match in re.finditer(r"TimeOfSlot\[(\d+)\]\s*=\s*(\d+);", page):
        index = int(match.group(1))
        slots[index] = Slot(index=index, timestamp=int(match.group(2)))

    for match in re.finditer(
        r"id='GroupTime(\d+)'.*?ShowSlot\(\d+,&quot;([^&]+)&quot;\)|"
        r"id='GroupTime(\d+)'.*?ShowSlot\(\d+,\"([^\"]+)\"\)",
        page,
        flags=re.DOTALL,
    ):
        timestamp = int(match.group(1) or match.group(3))
        label = html.unescape(match.group(2) or match.group(4))
        for index, slot in list(slots.items()):
            if slot.timestamp == timestamp:
                slots[index] = Slot(index=index, timestamp=timestamp, label=label)

    if not slots:
        raise ValueError("Could not find any TimeOfSlot entries on the event page.")

    return [slots[index] for index in sorted(slots)]


def parse_current_availability(page: str, person_id: int, slot_count: int) -> list[bool]:
    availability = [False] * slot_count
    pattern = re.compile(r"AvailableAtSlot\[(\d+)\]\.push\((\d+)\);")
    for match in pattern.finditer(page):
        index = int(match.group(1))
        available_person = int(match.group(2))
        if available_person == person_id and 0 <= index < slot_count:
            availability[index] = True
    return availability


def resolve_password(args: argparse.Namespace) -> str:
    if getattr(args, "password_env", None):
        value = os.environ.get(args.password_env)
        if value is None:
            raise ValueError(f"Environment variable {args.password_env!r} is not set.")
        return value

    if getattr(args, "password_stdin", False):
        return sys.stdin.read().rstrip("\n")

    return args.password or ""


def login(event_id: str, name: str, password: str) -> int:
    response = post_form(
        "ProcessLogin.php",
        {"id": event_id, "name": name, "password": password},
    )
    try:
        person_id = int(response)
    except ValueError as exc:
        raise ValueError(f"When2meet rejected login: {response}") from exc

    if person_id <= 0:
        raise ValueError(f"When2meet rejected login: {response}")
    return person_id


def save_times(
    event_id: str,
    person_id: int,
    password: str,
    slots: list[Slot],
    availability: list[bool],
    changed_slots: list[int],
    change_to_available: bool,
) -> None:
    binary = "".join("1" if value else "0" for value in availability)
    post_form(
        "SaveTimes.php",
        {
            "person": str(person_id),
            "event": event_id,
            "slots": ",".join(str(timestamp) for timestamp in changed_slots),
            "availability": binary,
            "password": password,
            "ChangeToAvailable": "true" if change_to_available else "false",
        },
    )


def parse_epoch_args(values: list[str]) -> set[int]:
    timestamps: set[int] = set()
    for value in values:
        for part in value.split(","):
            part = part.strip()
            if part:
                timestamps.add(int(part))
    return timestamps


def parse_range_args(values: list[str], timezone: str) -> list[tuple[int, int]]:
    tz = ZoneInfo(timezone)
    ranges: list[tuple[int, int]] = []
    for value in values:
        if "/" not in value:
            raise ValueError(f"Range must be START/END, got {value!r}.")
        start_raw, end_raw = value.split("/", 1)
        start = parse_local_datetime(start_raw, tz)
        end = parse_local_datetime(end_raw, tz)
        if end <= start:
            raise ValueError(f"Range end must be after start: {value!r}.")
        ranges.append((int(start.timestamp()), int(end.timestamp())))
    return ranges


def parse_local_datetime(value: str, tz: ZoneInfo) -> dt.datetime:
    normalized = value.strip().replace(" ", "T")
    parsed = dt.datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=tz)
    return parsed.astimezone(tz)


def desired_availability(
    slots: list[Slot],
    available_epochs: set[int],
    available_ranges: list[tuple[int, int]],
) -> list[bool]:
    wanted: list[bool] = []
    for slot in slots:
        in_epoch_set = slot.timestamp in available_epochs
        in_range = any(start <= slot.timestamp < end for start, end in available_ranges)
        wanted.append(in_epoch_set or in_range)
    return wanted


def command_inspect(args: argparse.Namespace) -> int:
    page = fetch_url(args.url)
    event_id = event_id_from_url_or_page(args.url, page)
    slots = parse_slots(page)
    print(f"event_id={event_id}")
    for slot in slots:
        label = f"  {slot.label}" if slot.label else ""
        print(f"{slot.timestamp}{label}")
    return 0


def command_login(args: argparse.Namespace) -> int:
    page = fetch_url(args.url)
    event_id = event_id_from_url_or_page(args.url, page)
    person_id = login(event_id, args.name, resolve_password(args))
    print(person_id)
    return 0


def command_debug(args: argparse.Namespace) -> int:
    page = fetch_url(args.url)
    event_id = event_id_from_url_or_page(args.url, page)
    slots = parse_slots(page)
    print(f"event_id={event_id}")
    print(f"slot_count={len(slots)}")
    print(f"first_slot={slots[0].timestamp} {slots[0].label or ''}".rstrip())
    print(f"last_slot={slots[-1].timestamp} {slots[-1].label or ''}".rstrip())

    if args.name:
        person_id = login(event_id, args.name, resolve_password(args))
        refreshed_page = fetch_url(args.url)
        current = parse_current_availability(refreshed_page, person_id, len(slots))
        print(f"person_id={person_id}")
        print(f"currently_available_slots={sum(current)}")

    return 0


def command_fill(args: argparse.Namespace) -> int:
    page = fetch_url(args.url)
    event_id = event_id_from_url_or_page(args.url, page)
    slots = parse_slots(page)
    password = resolve_password(args)
    person_id = login(event_id, args.name, password)

    refreshed_page = fetch_url(args.url)
    current = parse_current_availability(refreshed_page, person_id, len(slots))
    wanted = desired_availability(
        slots,
        parse_epoch_args(args.available_epoch or []),
        parse_range_args(args.available_range or [], args.timezone),
    )

    if args.merge:
        wanted = [old or new for old, new in zip(current, wanted)]

    current_available_slots = [
        slot.timestamp for slot, is_available in zip(slots, current) if is_available
    ]
    wanted_available_slots = [
        slot.timestamp for slot, is_available in zip(slots, wanted) if is_available
    ]

    if current_available_slots:
        save_times(
            event_id,
            person_id,
            password,
            slots,
            [False] * len(slots),
            current_available_slots,
            change_to_available=False,
        )

    if wanted_available_slots:
        save_times(
            event_id,
            person_id,
            password,
            slots,
            wanted,
            wanted_available_slots,
            change_to_available=True,
        )

    print(
        f"Saved {sum(wanted)} available slot(s) for {args.name} "
        f"on event {event_id} as person {person_id}."
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sign in to a When2meet event and set participant availability."
    )
    subcommands = parser.add_subparsers(dest="command", required=True)

    inspect = subcommands.add_parser("inspect", help="Print event id and slot timestamps.")
    inspect.add_argument("url")
    inspect.set_defaults(func=command_inspect)

    login_cmd = subcommands.add_parser("login", help="Create or sign in as a participant.")
    login_cmd.add_argument("url")
    login_cmd.add_argument("--name", required=True)
    login_cmd.add_argument("--password", default="")
    login_cmd.add_argument("--password-env")
    login_cmd.add_argument("--password-stdin", action="store_true")
    login_cmd.set_defaults(func=command_login)

    debug = subcommands.add_parser("debug", help="Print protocol and participant diagnostics.")
    debug.add_argument("url")
    debug.add_argument("--name", help="Optionally sign in and report this participant's saved slots.")
    debug.add_argument("--password", default="")
    debug.add_argument("--password-env")
    debug.add_argument("--password-stdin", action="store_true")
    debug.set_defaults(func=command_debug)

    fill = subcommands.add_parser("fill", help="Set availability for a participant.")
    fill.add_argument("url")
    fill.add_argument("--name", required=True)
    fill.add_argument("--password", default="")
    fill.add_argument("--password-env")
    fill.add_argument("--password-stdin", action="store_true")
    fill.add_argument(
        "--available-epoch",
        action="append",
        help="Available slot epoch seconds. Can be repeated or comma-separated.",
    )
    fill.add_argument(
        "--available-range",
        action="append",
        help="Local START/END range, e.g. 2026-05-19T09:00/2026-05-19T10:00.",
    )
    fill.add_argument("--timezone", default="UTC")
    fill.add_argument(
        "--merge",
        action="store_true",
        help="Keep existing available slots and add the requested slots.",
    )
    fill.set_defaults(func=command_fill)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        return args.func(args)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
