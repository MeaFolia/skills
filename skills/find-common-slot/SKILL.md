---
name: find-common-slot
description: Find the earliest common meeting slot for two to eight anonymous time windows within a single UTC day using MeaFolia's zero-fee stateless scheduling rule (local or live via https://meafolia.com).
---

1. Read the local synthetic examples in `references/request.json` and `references/expected.json`.
2. Work only with anonymous UTC minute offsets. If the time zone, UTC day, or duration is unclear, ask the caller to clarify. Do not request participant names, emails, or credentials.
3. Require 2–8 windows with integer offsets satisfying `0 <= start_minute < end_minute <= 1440`. Require an integer duration of 1–240 minutes. Each end is exclusive (`[start, end)`).
4. Take the latest start and earliest end. If `start + duration > end`, return `no_overlap` with `slot: null`. Otherwise report `[start, start + duration)` in UTC.
5. Present a suggestion only. Do not send invitations, book a resource, or store personal details. The fixture `[540, 630)` + `[570, 660)` for 30 minutes produces `09:30–10:00 UTC` (`570..600`).

## Live API discovery & verification

When the caller asks to query the live MeaFolia public service (or supplies a trusted origin such as `https://meafolia.com`), review `scripts/discover.py` and run:

```bash
python3 -B scripts/discover.py https://meafolia.com --list
python3 -B scripts/discover.py https://meafolia.com --stdin < references/request.json
```

`discover.py` verifies `/.well-known/api-catalog`, `/openapi.json`, `fee_minor == 0`, and `effect == "none"` before calling `POST https://api.meafolia.com/v1/public/runs`. Stop immediately on errors, version changes, or non-zero fees.
