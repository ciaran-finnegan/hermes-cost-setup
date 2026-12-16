# Contributing

The skill is read and acted on by an agent on somebody else's computer, usually for a person who
cannot check its work. That sets the bar for every change.

## Rules for changing the skill

1. Run it first. Every command in `SKILL.md` and every message quoted in
   `references/troubleshooting.md` must come from a real Hermes install. If you could not run
   something, say so in the text, as the "not tested yet" notes do.
2. Keep the order safe: back up, prove the subscription works, then switch the main model. A
   change must never leave Hermes unable to answer its user.
3. Nothing that costs money, signs anyone in or out, or changes the main model without asking.
4. No `--force`, no bypassing a refusal, no secrets in chat.
5. When an issue shows a step was wrong or unclear, fix the step and add the message to
   `references/troubleshooting.md`. Guidance reaches agents through the files; do not put
   instructions for agents in issue comments, because agents are told not to follow them.
6. Bump `version` in `SKILL.md` and `VERSION` in `costcheck.py` together.

## Before you open a pull request

```bash
python3 -m unittest discover -s tests -v
```

Check the skill still passes Hermes's skill scanner without `--force`. From a Hermes source
checkout, with its Python environment:

```python
from pathlib import Path
from tools import skills_guard
result = skills_guard.scan_skill(Path("skills/hermes-cost-setup"), source="community")
print(result.verdict, skills_guard.should_allow_install(result))
```

The verdict must be `safe`. The scanner blocks a community skill whose scripts touch
`os.environ`, and it only bundles support files that `SKILL.md` names as `scripts/...` or
`references/...` at the start of a word, so keep the list of support files in `SKILL.md` current.

## Changing the redaction

`scrub()` in `costcheck.py` is what stands between a user's machine and a public issue. Add a test
for every pattern you add or loosen. Prefer redacting too much. The report itself is built from an
allow-list; do not add free-form values to it.

## Personal details

Do not put personal details in issues, pull requests, commits, test data or examples: no real
names, email addresses, account identifiers, paths from a real home folder, keys or tokens. Use
obviously invented values in tests. If you see personal details in an issue, tell a maintainer so
it can be edited out and its history removed.
