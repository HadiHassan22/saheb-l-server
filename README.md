# Saheb l Server

A Discord bot for one server. It talks with members, does small things
for them when they ask, does what the admins ask, and reads the messages
Discord's AutoMod or a member flags so the admins hear about the ones
that matter. It punishes nobody: the admins decide.

## What it does

**Talk to it.** Tag Saheb or reply to one of its messages, in any channel,
in English, Arabic or Libanezy. It answers nothing else, so members talk to
each other freely; those messages, and a message a member tags it in a
reply to, are the only ordinary messages whose words it reads. It sees
images attached to them (up to 3, 5 MB each). It has a character:
Lebanese, anti-Israel and a bit communist, with a dry joke about bosses,
banks and sectarian leaders. The politics are flavour: they never change
how it treats a member or a request, and they stay out of the moderation
checks, whose questions are the same for everyone (`judge.py`). Asked to
joke with or roast the member asking, it does, briefly and only about
them. It never uses an em dash. Asked who Nabih Berri is, it replies
"tej rasak" at once, without the model.

The model understands the request, and code decides what is allowed.
Every tool is in one of four tiers, fixed in `assistant.py`:

| Tier | Rule | What |
| --- | --- | --- |
| Look | Answers from what the server shows | channels, roles members can join, events, the rules, the moderation settings, a member's avatar |
| Personal | Only the member asking, who can undo it: done at once | join or leave a role; nickname; an invite link (up to 10 uses, 24 hours, 5 a day) |
| Light | Small, shared, reversible: done at once, limited per member, noted in the admin channel | schedule or cancel your own event (Beirut time, 3 a day); a temporary voice channel (closes when empty or after up to 12 hours); start a thread; a message posted by the bot in a channel members can see and post in (no pings, no links, 5 a day) |
| Admin | Changes the server for everyone, or acts on a member: admins only, done at once | below |

What an admin can ask for (`admin_tools.py`), each noted in the admin
channel with who asked:

| Area | Changes |
| --- | --- |
| Channels and categories | create (text, voice or stage), rename; a channel's topic and slowmode |
| Roles | create (with a color, and whether members can join it), rename, recolor, delete; open an existing role to members or close it; give a role to a member, take it back, or give it to every member; the **depress** role, which nobody can join |
| Emojis, stickers, soundboard | add (from an image or sound file attached to the message, or to the one replied to), remove |
| Members | kick, ban, unban, timeout, lift a timeout, change or reset a nickname |
| Pins | pin or unpin a message, given its link |
| Moderation | add or remove AutoMod watch words; change a moderation setting within its range |

- **Who is an admin** is Discord's call: anyone with the Administrator
  permission, the owner included. It is checked in code, never decided by
  the model. A member isn't offered the admin tools, a call to one is
  refused, and claiming to be the owner changes nothing.
- **The bot never hands out power.** Roles it makes carry no permissions.
  It only gives, edits or deletes roles that carry none, and members can
  only join a role an admin opened to them, and only while it carries
  none. Anything with powers is left to Discord's own settings.
- **Nothing deletes a channel.** Its history is lost for good, and a chat
  message is too easy to misread. That stays in Discord's own settings.
- **Limits.** Each member can ask 20 times in 10 minutes (admins aren't
  limited), and the bot remembers their last few exchanges for half an
  hour.

**Avatars.** `/av` posts a member's avatar: pick a member, or leave it out
for your own. Or tag Saheb and say "av @someone".

## Moderation

AutoMod and members' 🚩 are the net. The bot reads what they catch and
tells the admins when a rule looks broken. **It takes no action against
anyone**: no warning, no timeout, no ban, no deleted message, no record
kept.

1. **AutoMod flags.** Broad watch lists in English, Arabic script and
   Libanezy (Arabic in Latin letters and digits) send matches to the bot
   without removing anything. They cover the many spellings of Lebanese
   swearing and of the n-word, spaced-out ones included. A few things
   Discord's AutoMod blocks outright, before anyone sees them: scam
   lures, Lebanese phone numbers, slurs, sexual content, mass mentions
   and spam. Those are still passed to the bot.
2. **Sectarian talk has a channel.** A narrow watch list of sect and
   community slurs, inflammatory slogans and religious insults is ignored
   inside the politics channel (`/setup`). Elsewhere, a first question is
   asked: is this clearly sectarian, political or religious talk, and at
   least inflammatory? Mild, passing or joking mentions go no further.
3. **A fast first check.** [Jev](https://openrouter.ai/typesafe/jev-1.13)
   reads the flagged message and the eight before it, and answers yes/no
   questions (harassment, hate, threats, doxxing, sexual content, scams,
   self-harm, and whether the message is talking to the moderator), plus
   how severe it is. It costs about $0.00002 a message, which is why the
   watch lists can afford to be broad.
4. **Routing, by Jev's highest score:**
   - **80% or more:** the admins are told, on Jev's word.
   - **30% to 80%, or the message talks to the moderator:** Jev is
     unsure, so Claude Haiku reads the conversation and decides whether
     there is anything to tell. When Haiku is unsure, there isn't.
     Offensive opinions and harsh words about ideas, beliefs, religions
     or politicians are allowed: the rules are about attacks on people,
     and Lebanese swearing built on sexual words is swearing.
   - **Under 30%:** cleared. Nothing happens and nobody is told.
5. **The admins are pinged.** The report goes to the admin channel, a
   private channel, with the member, a link to the message, the message
   itself behind a spoiler, the rule, how severe it looks, Jev's score
   and which check decided. The admin role is pinged (`/setup`), or the
   owner when none is set. What happens next is theirs to decide: they
   can act in Discord, or ask Saheb to time out, kick or ban.
   Severity is only a label to help them: severe means real danger to a
   real person (a serious threat, posted private information, anything
   sexual involving minors, a scam link), never words alone.
6. **Saheb scolds.** In the channel, Saheb replies to the message with a
   short, playful telling-off in its own voice, like a Lebanese uncle at
   a family lunch, with "Passed to the admins" and the rule underneath in
   small text. It is only words, written after the decision to report,
   and it keeps politics and religion out (`scold.py`).
7. **Members can flag a message with 🚩.** Telling Saheb about someone in
   chat only gives it your word, so it asks you to react to the message
   itself with 🚩. The bot takes the 🚩 off again at once, so nobody sees
   who flagged it, and judges the message from what it and the eight
   before it say, never from who flagged it. Jev checks it first, and
   anything it doesn't clear is always reviewed by Haiku before the
   admins hear of it. If no rule was broken, Saheb replies to the message
   in its own voice, with "Flagged with 🚩 · no rule broken" underneath.
   Each message is judged once, only within a day of being posted, and
   each member can flag 5 messages an hour (`flags.py`).

A member who seems to be talking about hurting themselves gets a private
message with Embrace's lifeline (1564). That alone is never reported.

After a report about a member, further alerts about them are left alone
for a minute, so a burst pings the admins once.

The numbers above are settings an admin changes by asking Saheb, each
within a range fixed in `settings.py`:

| Setting | Starts at | Can be set to |
| --- | --- | --- |
| How sure the first check must be to report on its own | 80% | 50% to 99% |
| How likely a message must look to get a second look | 30% | 10% to 90% |
| How sure the sectarian talk check must be to pass a message on | 80% | 50% to 99% |

Known limits:

- Discord's AutoMod never applies to members with Administrator or Manage
  Server, which includes the owner.
- Anything AutoMod or a 🚩 doesn't flag is never seen. That includes
  messages that tag the bot: it reads them to answer, not to moderate.
- The bot can only kick, ban or time out members whose highest role is
  below its own.

To see how the first check scores a set of example messages with the
current dials, run `calibrate.py` (see [Running it](#running-it)).

## Setup in the server

Nothing about the server is written into the code: no server, channel or
role id. The bot learns them when it runs (`config.py`), so moving to
another server needs no code change.

- **Home.** The bot runs one server and ignores any other it is in. Set
  `GUILD_ID` to the server's id; while the bot is in one server only, it
  can be left out. When the home changes, the ids kept for the old server
  are forgotten.
- **On arrival** it installs its AutoMod rules and makes one private
  channel, `#saheb-admin`, for AutoMod's alerts and its reports. It
  changes nothing else: no channels, no roles, no server settings. A
  server copied from another already has those rules under their plain
  names, filling every slot Discord allows, so the bot takes them over
  (renames them and points their alerts at the admin channel) instead of
  adding its own beside them. Any other AutoMod rule is left alone.
- **`/setup`** (admins) points it at another admin channel, picks the role
  it pings and the politics channel, or clears one.
- **`/ai-key`** (the owner) sets the OpenRouter key and a monthly budget.
  Until then the bot can't chat and flagged messages aren't read, which
  it says in the admin channel; AutoMod's own blocks still work.

## Costs

Everything goes through the owner's OpenRouter key and monthly budget
(`ai.py`), and only to providers with zero data retention: they keep
nothing members write. The budget records what OpenRouter actually
billed. Chat is DeepSeek V4.1 Flash, picked with `chat_eval.py` because
it writes Libanezy best, at about 0.03 of a cent an answer:
a member's request carries about 1,900 tokens of instructions and tools,
an admin's about 3,100. Jev does the first check; Claude Haiku 4.5 does
the second look and writes Saheb's replies to flagged messages. When the budget is spent, the AI
pauses until next month.

## Files

| File | What it does |
| --- | --- |
| `bot.py` | Entrypoint: connects, finds its server, loads everything |
| `config.py` | Which server is home, the admin channel and role, who is an admin, `/setup` |
| `chat.py` | Answering when tagged or replied to: rate limit, memory |
| `assistant.py` | What the bot may do when asked: the persona, the tools and their tiers, the conversation |
| `quick.py` | What any member gets at once: personal and light actions, with their limits |
| `admin_tools.py` | What an admin gets at once |
| `automod.py` | The AutoMod rules and watch lists |
| `judge.py` | The questions, routing and verdicts for a flagged message; no Discord |
| `moderator.py` | Handles AutoMod alerts and 🚩 flags and reports to the admins; `/ai-key` |
| `flags.py` | The 🚩 reaction: who may flag what, and how often |
| `scold.py` | Saheb's reply to a reported message, and to a 🚩 that broke no rule; no Discord |
| `rules.py` | The rules of conduct the checks judge against |
| `settings.py` | The moderation settings and their fixed ranges |
| `avatars.py` | `/av` |
| `ai.py` | The OpenRouter key, every model call, and the monthly budget |
| `store.py` | Saves state as JSON files on the volume |
| `health.py` | `/healthz`, for Railway |
| `calibrate.py` | Scores example messages with the real first check |
| `chat_eval.py` | Compares chat models on example messages: tool, script, the answer itself, speed, cost |
| `fakes.py`, `test_*.py` | Tests that need no network, no keys and no Discord server |

## Running it

1. **In the [Discord developer portal](https://discord.com/developers/applications):**
   create an application and add a bot. Under **Bot**, turn on **Message
   Content Intent** and **Server Members Intent** (the bot won't start
   without them), and copy the token.
2. **Invite the bot** to the server with the `bot` and
   `applications.commands` scopes and the **Administrator** permission,
   and drag its role above the roles of members it should be able to act
   on.
3. **Start it** (below, or on Railway) with `DISCORD_TOKEN` and
   `GUILD_ID`.
4. **As the server owner, run `/ai-key`** and paste an
   [OpenRouter](https://openrouter.ai/keys) key and a monthly budget.
5. **Run `/setup`** to pick the role it pings and the politics channel.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python -W ignore -m unittest     # tests
.venv/bin/python bot.py                    # needs DISCORD_TOKEN in .env
OPENROUTER_API_KEY=sk-or-... .venv/bin/python calibrate.py
OPENROUTER_API_KEY=sk-or-... .venv/bin/python chat_eval.py   # compare chat models
```

## Hosting on Railway

- **Variables:** `DISCORD_TOKEN`, and `GUILD_ID` (the server's id).
- **Volume:** attach one, at any mount path. The bot finds it through
  `RAILWAY_VOLUME_MOUNT_PATH`, which Railway sets itself. Without a
  volume, every redeploy forgets the setup, the settings and the AI key.
- **Health check:** `railway.json` starts `python bot.py` and waits for
  `/healthz` to answer before treating a deploy as live, so a version that
  fails to connect never replaces the one that works.
- **Deploys:** from the repository's `main` branch, on every push.
