# when2meet-cli

A tiny, dependency-free command line tool for filling out When2meet availability.

It can inspect an event, sign in as a participant, and submit availability ranges from your terminal. It is useful for scripts, agents, or anyone who wants to fill a When2meet without dragging boxes in the browser.

> This is an unofficial tool. When2meet does not publish a public API; this CLI uses the same participant endpoints called by the website.

## Features

- Inspect event slots and their epoch timestamps.
- Create or sign in as a participant with a name and optional event password.
- Fill availability by local datetime ranges.
- Fill availability by exact slot timestamps.
- Debug an event and verify how many slots a participant currently has saved.
- No runtime Python dependencies.

## Install

Clone the repo, then install from the project directory:

```sh
python3 -m pip install .
```

If your user Python script directory is on `PATH`, this installs:

```sh
when2meet-cli --help
```

You can also run the script directly:

```sh
python3 when2meet_cli.py --help
```

## Quick Start

Inspect a When2meet event:

```sh
when2meet-cli inspect 'https://www.when2meet.com/?12345678-AbCdE'
```

Fill availability for a participant:

```sh
when2meet-cli fill 'https://www.when2meet.com/?12345678-AbCdE' \
  --name 'Ada' \
  --timezone 'America/New_York' \
  --available-range '2026-06-01T09:00/2026-06-01T11:30' \
  --available-range '2026-06-02T14:00/2026-06-02T16:00'
```

If the event uses a participant password, prefer an environment variable instead of putting the password directly in shell history:

```sh
export WHEN2MEET_PASSWORD='your-event-password'

when2meet-cli fill 'https://www.when2meet.com/?12345678-AbCdE' \
  --name 'Ada' \
  --password-env WHEN2MEET_PASSWORD \
  --timezone 'America/New_York' \
  --available-range '2026-06-01T09:00/2026-06-01T11:30'
```

## Commands

### `inspect`

Print the event id and every selectable slot:

```sh
when2meet-cli inspect 'https://www.when2meet.com/?12345678-AbCdE'
```

Example output:

```text
event_id=12345678
1780318800  Mon 01 Jun 2026 09:00:00 AM EDT
1780319700  Mon 01 Jun 2026 09:15:00 AM EDT
```

### `login`

Create or sign in as a participant and print the participant id:

```sh
when2meet-cli login 'https://www.when2meet.com/?12345678-AbCdE' \
  --name 'Ada'
```

### `debug`

Print protocol and participant diagnostics:

```sh
when2meet-cli debug 'https://www.when2meet.com/?12345678-AbCdE' \
  --name 'Ada' \
  --password-env WHEN2MEET_PASSWORD
```

### `fill`

Replace a participant's availability with the requested slots:

```sh
when2meet-cli fill 'https://www.when2meet.com/?12345678-AbCdE' \
  --name 'Ada' \
  --timezone 'America/New_York' \
  --available-range '2026-06-01T09:00/2026-06-01T11:30'
```

Add to existing availability instead of replacing it:

```sh
when2meet-cli fill 'https://www.when2meet.com/?12345678-AbCdE' \
  --name 'Ada' \
  --timezone 'America/New_York' \
  --available-range '2026-06-01T09:00/2026-06-01T11:30' \
  --merge
```

Fill exact epoch-second slots from `inspect`:

```sh
when2meet-cli fill 'https://www.when2meet.com/?12345678-AbCdE' \
  --name 'Ada' \
  --available-epoch 1780318800,1780319700
```

## Password Options

When2meet participant passwords are optional. If you need one, choose one of:

```sh
--password 'value'
--password-env ENV_VAR_NAME
--password-stdin
```

`--password-env` is usually the safest for interactive terminal use.

## Notes

- `fill` replaces the participant's availability by default.
- `--merge` preserves existing available slots and adds the requested slots.
- Datetime ranges are interpreted in `--timezone` when they do not include an explicit offset.
- Slot matching is based on the event page's `TimeOfSlot[...]` array, so the CLI does not assume a fixed number of days or columns.
- Tested with SpecificDates events.

## How It Works

When2meet's event page currently embeds selectable slots as JavaScript:

```text
TimeOfSlot[index] = epoch_seconds;
AvailableAtSlot[index].push(person_id);
```

The website signs in with `ProcessLogin.php` and saves participant availability with `SaveTimes.php`. This CLI reads the slot array, builds the same binary availability string the browser sends, and posts it back to When2meet.

## License

MIT
