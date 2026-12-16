# Troubleshooting

Messages you may see, what they mean and what to do. Most are quoted from a real Hermes install
(main branch, December 2026). Those marked (docs) come from the plugin's documentation and were
not seen live. If yours reads differently, say so in a report.

## Commands that will not run for you

| Message | Meaning | Do |
|---|---|---|
| `'hermes model' requires an interactive terminal.` | The picker needs a person at a terminal. | Give the user the command and the choices; wait. |
| `'hermes fallback add' requires an interactive terminal.` | Same. | Same. |

`claude auth login` also needs the user: it opens a browser page and may ask for a pasted code.

## Claude Code CLI and sign-in

| Message | Meaning | Do |
|---|---|---|
| `Claude Code (subscription) needs the claude command, and Hermes can't find it.` | The CLI is not installed where Hermes runs. | Step 3. The message carries the install command. |
| `Claude Code is not installed where Hermes runs … set CLAUDE_SUBSCRIPTION_DIRECTSDK_COMMAND to its full path` | The CLI is missing, or installed somewhere Hermes does not look. | Install it, or set that variable to the CLI's full path. |
| `Claude Code isn't signed in. Sign in with claude auth login` | Installed, signed out. | The user runs `claude auth login`. |
| `Claude Code (subscription) is not connected: no API key or login was found for it.` | `/model` refused the switch because the provider is not ready. | Go back to step 3. Nothing was changed. |
| `400 Claude Code … does not support this model` (docs) | The CLI is too old for that model. | `claude update`. |
| `Claude Code gave no usage answer (needs a version with get_usage)` | The CLI is too old to report plan limits. | `claude update`. |

## Model and provider names

| Message | Meaning | Do |
|---|---|---|
| `Unknown provider '…'` | The plugin is not installed, or the name is misspelt. | Step 2, then check the spelling: `claude-subscription-directsdk-experimental`. |
| `Model not found for provider claude-subscription-directsdk-experimental` (docs) | Another vendor's model name was left in a setting. | Use `sonnet`, `haiku` or `opus`. |
| `hermes doctor`: `auxiliary.<task>.provider '…' does not resolve` | That auxiliary task points at a provider that is not ready or is misspelt. | Fix the sign-in (step 3) or the name (step 7). |

`hermes config set` never produces these errors: it stores a wrong name silently. Always read the
value back.

## Plugins

| Message | Meaning | Do |
|---|---|---|
| The install is refused because the plugin `Requires Hermes >=…` (docs) | Hermes is older than the plugin needs. | Ask the user, then `hermes update`. |
| `Plugin '…' already exists.` | It is installed already. | Carry on. `hermes plugins update <name>` refreshes it. |
| `Plugin installed but not enabled.` | Normal for `cost-sentinel`. | `hermes plugins enable cost-sentinel`. |
| ``Unknown command `/cost`.`` | `cost-sentinel` is not enabled. | Enable it. |
| ``Unknown command `/backup`.`` | `/backup` exists only inside the interactive `hermes` chat. | The user types it there, or copy the config backup into place. |

## Billing signals

| Message | Meaning | Do |
|---|---|---|
| `Claude plan limit reached (resets at …)` (docs) | The plan limit was reached and `extra_usage` is `stop`. | Expected. Wait for the reset, or use the fallback the user chose in step 8. |
| `Third-party apps now draw from your extra usage` (docs) | Anthropic is billing these requests outside the plan. | Stop. Tell the user at once. Report it. |
| A model in the picker carries `· usage credits` (docs) | That model is billed on top of the plan. | Do not select it. |
| `COST SENTINEL — daily budget reached.` | The daily budget stopped the turn. | Expected. The user raises it with `/cost set <amount>` or clears it with `/cost resume`. |

## Hermes stopped answering after the model switch

The user opens a terminal and runs the rescue command from step 6:

```bash
hermes -z "/model <old model> --provider <old provider> --global"
```

If that fails too, they copy the config backup from step 1 back into place.

## Things nobody has tested yet

- A full run against a real Claude subscription (steps 5 and 6).
- macOS and Windows.
- A Hermes installed with the official installer, on the stable release channel.

If you are running in one of these situations, a short report saying what worked is as useful as
one saying what broke.
