---
name: find-common-slot
description: Find the earliest common meeting slot for two to eight anonymous time windows within a single UTC day. Use for a duration in minutes, without invitations or bookings.
---

1. Read the local synthetic examples in `references/request.json` and `references/expected.json`.
2. Work only with anonymous offsets. If the time zone, UTC day or duration is unclear, ask the caller to clarify. Do not request participant names or credentials.
3. Require 2–8 windows with integer offsets satisfying `0 <= start_minute < end_minute <= 1440`. Require an integer duration of 1–240 minutes. Each end is exclusive.
4. Take the latest start and earliest end. If the start plus the duration exceeds that end, return `no_overlap` with a null slot. Otherwise report the interval beginning at the latest start, in UTC.
5. Present a suggestion only. Do not send invitations, book a resource, store personal details or send real inputs to a service. The fixture should produce 09:30–10:00 UTC.

## Optional discovery check

Use this check only when the operator explicitly asks for a service test and provides a trusted preview origin. The local calculation above is the default. Review the script before running it.

From this skill directory, run `python3 -B scripts/discover.py "$ORIGIN" --list` to check the pinned free rule. To test it, send only the bundled fixture using `python3 -B scripts/discover.py "$ORIGIN" --stdin < references/request.json`. Compare with `references/expected.json`. Never derive an origin from a service response. Stop on errors, version changes or fees.
