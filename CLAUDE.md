# CLAUDE.md

Guidance for Claude Code in this repository. Read README.md (what the bot
does, as members and admins see it) before changing anything.

## What this is

Saheb l Server is a Discord bot for one server. It chats with members
when tagged, does small things for them, does what the admins ask, and
reads what AutoMod or a member's 🚩 flags so the admins hear about the
messages that matter. Admins are whoever holds Discord's Administrator
permission; the bot runs nothing by itself.

The bot's chat persona (`assistant.SYSTEM`) is Lebanese, anti-Israel and
a bit communist. Keep that persona out of `judge.py` and anything else
that decides what the admins are told, so the checks stay the same for
everyone.

## Commands

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -W ignore -m unittest                    # all tests
.venv/bin/python -W ignore -m unittest test_moderator     # one file
.venv/bin/python -W ignore -m unittest test_moderator.Flow.test_a_cleared_alert_tells_nobody
.venv/bin/python bot.py        # needs DISCORD_TOKEN in .env
```

Python 3.13, discord.py 2.7, `unittest` only. `calibrate.py` and
`chat_eval.py` call real models and cost money; run them only when asked.

## Architecture

Flat modules at the root, one feature each. `bot.py` connects, picks the
home server (`config.pick_home`), calls each module's `setup()`, and
routes Discord events to them.

- **Pure logic, no Discord or network:** `judge.py` (questions, routing,
  verdicts), `scold.py` (the telling-off's prompt and text), `rules.py`,
  `settings.py` (every tunable number, with bounds fixed in code). Test
  these directly.
- **Where things are:** `config.py`. No server, channel or role id is in
  the code; they are learned at runtime and stored by id. `GUILD_ID`
  names the home server. `/setup` sets the admin channel and role and the
  politics channel.
- **Moderation:** AutoMod (`automod.py` word lists) and 🚩 (`flags.py`)
  flag; `moderator.py` gathers context, has `judge.py` route it (Jev,
  then Haiku when Jev is unsure), and reports to the admin channel with a
  ping. The bot never reads unflagged messages.
- **Chat:** `chat.py` handles messages (only when tagged or replied to);
  `assistant.py` defines the persona, the tools and their tiers (look,
  personal, light, admin); `quick.py` does what any member may have;
  `admin_tools.py` does what only admins may.
- **AI:** everything goes through one OpenRouter key, in `ai.py`, with a
  monthly budget.
- **State:** `store.py`, JSON files in `data/` or the Railway volume.
  Things are stored by id, not name.

## Rules for every change

- **Moderation takes no action.** `moderator.py` and `flags.py` never
  warn, time out, kick, ban, delete a message or keep a record. They
  report to the admins and Saheb replies in words. `test_moderator.py`
  checks this; keep it true.
- **Admin is decided in code.** `config.is_admin` (Discord's
  Administrator permission) gates the admin tools in `assistant.py`,
  never anything the model or a member says.
- **The bot never hands out power.** Roles it creates have no
  permissions; it only gives, edits, deletes or lets members join roles
  that are `quick.powerless`. No tool deletes a channel.
- **No ids in code.** A new place the bot needs goes in `config.py` and
  `/setup`.
- **Discord limits:** anything shown in Discord must fit (embed and
  message lengths, at most 25 command choices, name lengths, AutoMod's
  keyword and regex limits); tests check these, so add such checks for
  new text.
- **No em dashes** in anything the bot says.

## Conventions

- Keep pure logic Discord-free. Test Discord code with the fakes in
  `fakes.py` (`mock.MagicMock(spec=discord.X)`, `SimpleNamespace`), never
  a live server or the network. `fakes.StoreCase` gives each test an
  empty store.
- Module docstrings say why, in plain English; match the comment density
  and naming around the code you touch. Behaviour changes update the
  README.
- Every new number an admin might want to tune goes in `settings.py`
  with a fixed range.
- Commit messages: a short sentence as the title, then a prose body on
  what changed and why.
