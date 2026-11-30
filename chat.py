"""Members talk to the bot in their own words, in any channel
(assistant.py decides what it may do).

It answers only when tagged or replied to, wherever that is, so members
talk to each other freely without every message costing an answer, and
the bot never reads what an ordinary message says. Tagged in a reply to
someone else's message, it reads that message and sees its attachments:
the member pointed it there.

Each member gets a short memory of their own recent exchanges, forgotten
after half an hour, and a limit on how often they can ask, because every
answer costs the owner's AI budget. Admins are not limited; the monthly
budget in ai.py still caps the spending.
"""

import collections
import logging
import re
import time

import discord

import ai
import assistant
import config

log = logging.getLogger("chat")

PER_WINDOW, WINDOW = 20, 10 * 60     # messages per member per window
MEMORY, MEMORY_TTL = 6, 30 * 60       # turns kept per member, and for how long
BERRI_REPLY = "tej rasak"
_BERRI = re.compile(r"nabih\s+b\w*r{1,2}[iy]|نبيه\s+بري", re.IGNORECASE)
_WHO = re.compile(r"\bwho\b|\bmeen\b|مين|من هو|من هي", re.IGNORECASE)

_asked = collections.defaultdict(collections.deque)
_memory = {}


def asks_who_berri_is(text):
    """True if the words ask who Nabih Berri is, in English, Libanezy or Arabic."""
    return bool(_BERRI.search(text) and _WHO.search(text))


def allowed(member_id, now):
    """True if this member may ask again now, and counts the question."""
    asked = _asked[member_id]
    while asked and now - asked[0] > WINDOW:
        asked.popleft()
    if len(asked) >= PER_WINDOW:
        return False
    asked.append(now)
    return True


def history(member_id, now):
    kept = _memory.get(member_id)
    if not kept or now - kept[0] > MEMORY_TTL:
        return []
    return kept[1]


def remember(member_id, now, question, answer):
    """Keep the exchange as plain text: tool rounds are not replayed."""
    turns = history(member_id, now) + [
        ai.said(question), ai.answered(ai.Reply(text=answer))]
    _memory[member_id] = (now, turns[-MEMORY:])


async def replied_to(message):
    """The message this one replies to, whoever wrote it, or None."""
    ref = message.reference
    if ref is None or ref.message_id is None:
        return None
    replied = ref.resolved if isinstance(ref.resolved, discord.Message) else None
    if replied is None and ref.cached_message is None:
        try:
            replied = await message.channel.fetch_message(ref.message_id)
        except discord.HTTPException:
            return None
    return replied or ref.cached_message


def tagged(message, me):
    """True if the message mentions the bot, or its own role (Discord often
    offers the role when someone types @Saheb)."""
    return (any(m.id == me.id for m in message.mentions)
            or any(r.is_bot_managed() and r in me.roles for r in message.role_mentions))


def strip_tag(content, me):
    """The message without the bot's own mention or role mention."""
    for tag in [f"<@{me.id}>", f"<@!{me.id}>"] + [
            f"<@&{r.id}>" for r in me.roles if r.is_bot_managed()]:
        content = content.replace(tag, "")
    return " ".join(content.split())


def framed(message, me, replied, mine):
    """What the model is told the member said: their words, and in
    brackets what code knows about the message."""
    text = strip_tag(message.content, me)[:1500] or "(tagged you with no text)"
    others = [m for m in message.mentions if m.id != me.id]
    if others:
        # The model sees raw mentions; name them, so a tool about a member
        # carries the exact member meant.
        text += "\n(Mentioned: " + ", ".join(
            f"{m.display_name} = <@{m.id}>" for m in others) + ")"
    if mine and replied.content:
        # It may be an answer to someone else, not in this member's memory.
        text += f"\n(Replying to your message: {replied.content[:500]})"
    if message.attachments:
        text += f"\n({len(message.attachments)} attachment(s))"
    if replied is not None and not mine:
        text += f"\n(Replying to {replied.author.display_name}'s message"
        if replied.content:
            text += f": {replied.content[:500]}"
        if replied.attachments:
            first, count = len(message.attachments) + 1, len(replied.attachments)
            text += (f"\n... with {count} attachment(s): number {first}"
                     + (f" to {first + count - 1}" if count > 1 else ""))
        text += ")"
    return text


async def on_message(message):
    if message.author.bot or message.guild is None:
        return
    if not (message.content.strip() or message.attachments):
        return
    if message.guild.id != config.home_id():
        return
    me = message.guild.me
    replied = await replied_to(message)
    mine = replied is not None and replied.author.id == me.id
    if not mine and not tagged(message, me):
        return
    admin = config.is_admin(message.author)
    now = time.time()
    if not admin and not allowed(message.author.id, now):
        return await message.reply("You've asked a lot in a short time. Give it a few "
                                   "minutes.", mention_author=False)
    if asks_who_berri_is(strip_tag(message.content, me)):
        return await message.reply(BERRI_REPLY, mention_author=False)
    # Tagged in a reply to someone else's message ("make this an emoji"),
    # the bot sees its pictures too, so nobody has to post it again.
    theirs = list(replied.attachments) if replied is not None and not mine else []
    ctx = assistant.Context(guild=message.guild, member=message.author,
                            channel=message.channel,
                            attachments=list(message.attachments) + theirs, admin=admin)
    text = framed(message, me, replied, mine)
    try:
        async with message.channel.typing():
            answer = await assistant.respond(ctx, history(message.author.id, now), text)
    except ai.Unavailable as e:
        return await message.reply(f"I'm paused: {e}.", mention_author=False)
    except ai.ProviderError as e:
        log.warning(f"chat failed: {e}")
        return await message.reply("I couldn't think just now. Try again in a minute.",
                                   mention_author=False)
    remember(message.author.id, now, f"{message.author.display_name}: {text}", answer)
    await message.reply(answer[:2000], embeds=ctx.embeds, mention_author=False,
                        allowed_mentions=discord.AllowedMentions.none())
