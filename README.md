# MeaFolia Skills

Agent skills for MeaFolia's public, zero-fee, stateless capabilities.

## Available skills

- **`find-common-slot`** (`skills/find-common-slot/SKILL.md`): find the earliest shared UTC meeting slot for 2–8 anonymous minute intervals, either locally or via live RFC 9727 discovery on `https://meafolia.com`.

## Installation

Install with the Skills CLI:

```bash
npx skills add MeaFolia/skills
```

Or open `skills/find-common-slot/SKILL.md` directly in any agent that supports local skills. No login, API key, or external dependency is required.

## License

MIT — see [LICENSE](LICENSE).
