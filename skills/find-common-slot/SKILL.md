---
name: find-common-slot
description: Find the earliest common meeting slot for two to eight anonymous time windows within a single UTC day. Use for a duration in minutes, without invitations or bookings.
---

1. Read the local synthetic examples in `references/request.json` and `references/expected.json`.
2. Work only with anonymous offsets. If the time zone, UTC day or duration is unclear, ask the caller to clarify. Do not request participant names or credentials.
3. Require 2–8 windows with integer offsets satisfying `0 <= start_minute < end_minute <= 1440`. Require an integer duration of 1–240 minutes. Each end is exclusive.
4. Take the latest start and earliest end. If the start plus the duration exceeds that end, return `no_overlap` with a null slot. Otherwise report the interval beginning at the latest start, in UTC.
5. Present a suggestion only. Do not send invitations, book a resource, call a remote service or store personal details. The fixture should produce 09:30–10:00 UTC.
