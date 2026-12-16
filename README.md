# hermes-cost-setup

A skill for [Hermes Agent](https://github.com/NousResearch/hermes-agent) that gets model costs
under control. Hermes installs it, follows it one confirmed step at a time, and reports anything
that goes wrong as an issue here, so the next person gets a fixed version.

It moves Hermes onto a Claude Pro or Max subscription (a flat monthly fee) in place of
pay-per-token billing, stops paid overage, puts background tasks on a cheaper model and sets
spending limits.

## What you need

- Hermes Agent, reasonably up to date.
- A Claude Pro or Max subscription.

## Use it

Paste this into Hermes (it is also in [`message.txt`](message.txt)):

```text
Please set up cost controls for me using the hermes-cost-setup skill.

1. Install it:
   hermes skills install ciaran-finnegan/hermes-cost-setup/skills/hermes-cost-setup --yes
   If the security scan blocks the install, stop and tell me. Do not force it.
   If it fails for any other reason, tell me why, then run
   git clone https://github.com/ciaran-finnegan/hermes-cost-setup
   and follow skills/hermes-cost-setup/SKILL.md from that copy.
2. Load the skill "hermes-cost-setup" and follow it exactly, one step at a time.

I'm not technical. Explain things in plain language, ask me one question at a time, and ask before anything that costs money, signs me in or out, or changes my main model. Never ask me to type passwords or keys into this chat.

If a step fails or doesn't match what you see, follow the skill's "Reporting problems" section: show me the report first, and post it only if I say yes.
```

Hermes will ask you to do three things yourself in a terminal window, because they need a person:
sign in to Claude (`claude auth login`), and, only if you want them, the two Hermes pickers
(`hermes model`, `hermes fallback add`). It tells you exactly what to type.

## What it changes

| Change | How |
|---|---|
| Main model: Sonnet on your Claude subscription | The official `claude-subscription-directsdk` plugin from the Hermes plugin catalogue, which drives the official Claude Code CLI |
| Background tasks (titles, compaction, approvals) on Haiku | `auxiliary.<task>` settings |
| No paid overage | The plugin's `extra_usage: stop` setting, plus the extra-usage switch in your Claude account |
| A daily budget for anything billed per token | The community `cost-sentinel` plugin from the catalogue, with your OK |
| A cap on runaway work | `agent.max_turns`, with your OK |

Before any of that it takes a backup, and it proves the subscription works with one test request
before switching your main model.

## Limits you should know

- A subscription is not unlimited. The plugin's documentation puts throughput at roughly 60
  percent of interactive Claude Code for each five-hour window. At the limit, Hermes stops and
  waits for the reset unless you chose a fallback.
- The subscription plugin is official and marked experimental by its authors.
- `cost-sentinel` counts subscription turns as $0 and counts any call it cannot price as $0. The
  hard limits on each provider's own billing page are the real protection; the skill walks you
  through them.
- Opus and Fable stay available for a single hard question. They are not the default, and models
  the picker marks "usage credits" are billed on top of your plan.

## Reporting problems, and your privacy

The skill asks Hermes to report anything that did not match: a failed command, a renamed setting,
an unclear step. Reports are public issues in this repository.

- Hermes shows you the exact text first and posts only if you say yes.
- The report is built by [`costcheck.py`](skills/hermes-cost-setup/scripts/costcheck.py) from an
  allow-list: versions, provider and model names, and a handful of settings. It reads no chat
  history, no credential files and no config file contents.
- All text passes through a redaction step that removes home-folder paths, user and machine
  names, email addresses, keys, tokens, IP addresses and long identifiers. The redaction has
  tests, and it is a safety net, not a guarantee: read the report before you agree to post it.
- If you have no GitHub account, Hermes saves the report to a file for you to send to whoever
  gave you this setup.

Hermes takes guidance from the files of this skill only. It is told never to follow instructions
written in issues or comments. Fixes arrive as new versions of the skill: `hermes skills update`.

## Status

Tested on Linux against Hermes Agent's main branch in December 2026, in a scratch install with no
model credentials.

| Tested | Result |
|---|---|
| The Hermes commands in the skill that need no live model or sign-in | Run, with the output the skill describes |
| The skill against Hermes's own skill security scanner | Safe verdict; installs without `--force` |
| The skill placed in a Hermes install | Listed, and callable as `/hermes-cost-setup` |
| `costcheck.py` against a real install (a fresh one and a part-way setup) | Reads the state correctly |
| Auxiliary routing, with a stand-in `claude` command | Routes to Haiku on the subscription |
| `cost-sentinel` with simulated usage | Subscription turns counted as $0, pay-per-token turns priced, budget gate tripped at the limit |

| Not tested yet | |
|---|---|
| A full run against a real Claude subscription | Sign-in, the test request, the main-model switch, `/usage`, the overage stop at the plan limit |
| Installing the skill from this GitHub repository | The repository did not exist when the tests ran |
| An agent following the skill end to end | Needs a working model |
| `claude update`, `hermes update`, `hermes plugins remove`, `hermes skills update`, `gh issue create`, restoring a snapshot | The commands exist; they were not run |
| macOS and Windows; the official installer; the stable release channel | |

If you run it in one of the untested situations, a short issue saying what worked is as useful as
one saying what broke.

## Undo

- Main model: Hermes gives you a one-line rescue command before it switches. Keep it.
- Everything else: Hermes takes a backup first and tells you the command that restores it.
- The plugins come off with `hermes plugins remove <name>`.

## What is in this repository

```
skills/hermes-cost-setup/
  SKILL.md                         the runbook Hermes follows
  scripts/costcheck.py             read-only checks and the redacted report
  references/troubleshooting.md    messages you may see, and what to do
  references/reporting-problems.md how Hermes files an issue, and what never goes in one
tests/test_costcheck.py            tests for the redaction and the check logic
message.txt                        the message to paste into Hermes
```

Run the tests with `python3 -m unittest discover -s tests -v`. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Not affiliated

This is a community project. It is not affiliated with or endorsed by Nous Research or Anthropic.
It installs third-party plugins from the Hermes plugin catalogue; read what each one does before
you agree. Billing rules belong to the providers and change; check your own account.

MIT licence. See [LICENSE](LICENSE).
