"""Reads what AutoMod and members' 🚩 flag (flags.py), and tells the admins
when a rule looks broken. Also the owner's /ai-key.

The bot takes no action against anyone: no warning, no timeout, no
deleted message, no ban, no record kept. It gathers the conversation
around a flagged message, has it judged (judge.py), and when there is
something to tell, pings the admins in the admin channel with what was
said and why it was flagged. What happens next is theirs to decide. In
the channel, Saheb replies to the message with a telling-off (scold.py),
which is only words.

The bot never reads messages AutoMod or a member did not flag. For a
flagged one it reads the few messages before it, because the same word is
a joke in one conversation and an attack in another.

A message with one of the sectarian watch words is handled with care:
inside the politics channel, where that talk belongs, nothing happens at
all, and elsewhere it is classified first and only passed on when it is
clearly very sectarian, inflammatory or inciting (see judge.py).

A member who seems to be talking about hurting themselves gets a private
message with a support line. That alone is never reported.
"""

import asyncio
import logging
import time

import discord
from discord import app_commands

import ai
import automod
import config
import judge
import rules
import scold
import settings

log = logging.getLogger("moderator")

CONTEXT_MESSAGES = 8
# One message can trip several rules, and each sends its own alert.
DUPLICATE_WINDOW = 5 * 60
# Right after a report, further alerts from the same member (a spam burst)
# are left alone instead of pinging the admins again and again.
COOLDOWN = 60
SUPPORT_LINE = (
    "It sounded like you might be going through something heavy. You're not "
    "in any trouble. If you're in Lebanon, Embrace's lifeline is free and "
    "confidential: call **1564**. If you're somewhere else, please reach out "
    "to someone you trust or a local helpline."
)
COLOURS = {judge.MILD: discord.Colour.gold(), judge.SERIOUS: discord.Colour.orange(),
           judge.SEVERE: discord.Colour.red()}

_locks = {}
_seen = {}
_reported = {}
_supported = {}
_paused_notice = None


def lock(member_id):
    """One alert or flag about a member is handled at a time."""
    return _locks.setdefault(member_id, asyncio.Lock())


def _fresh(key, now):
    """True the first time `key` is seen in DUPLICATE_WINDOW."""
    for old in [k for k, t in _seen.items() if now - t > DUPLICATE_WINDOW]:
        del _seen[old]
    if key in _seen:
        return False
    _seen[key] = now
    return True


def _cooling(member_id, now):
    return now - _reported.get(member_id, 0) < COOLDOWN


async def on_automod_action(execution: discord.AutoModAction):
    if execution.action.type != discord.AutoModRuleActionType.send_alert_message:
        return
    if execution.guild_id != config.home_id() or not execution.content:
        return
    now = time.time()
    if not _fresh((execution.user_id, execution.message_id or execution.content), now):
        return
    async with lock(execution.user_id):
        try:
            await handle(execution)
        except Exception as e:
            log.error(f"alert from {execution.user_id} could not be handled: {e!r}")


async def _context(channel, message_id):
    lines = []
    before = discord.Object(message_id) if message_id else None
    async for message in channel.history(limit=CONTEXT_MESSAGES, before=before):
        text = message.content or ("(attachment)" if message.attachments else "")
        if text:
            lines.append(f"[{message.author.display_name}]: {text[:300]}")
    return list(reversed(lines))


async def _ask(guild, what, call):
    """An AI call's answer, or None when the AI is paused or failed."""
    try:
        return await call
    except ai.Unavailable as e:
        await _paused(guild, str(e))
    except ai.ProviderError as e:
        log.warning(f"{what} failed: {e}")
    return None


async def handle(execution):
    """An AutoMod alert: report it, or let it go."""
    guild = execution.guild
    member = execution.member or await guild.fetch_member(execution.user_id)
    if member.bot or _cooling(member.id, time.time()):
        return
    channel = execution.channel or await guild.fetch_channel(execution.channel_id)
    content = execution.content[:1000]
    talk = automod.sectarian_hit(content)
    if talk:
        politics = config.get("politics_channel")
        if politics and politics in (channel.id, getattr(channel, "parent_id", None)):
            return  # where that talk belongs: inside, nothing is flagged
    state = judge.state(await _context(channel, execution.message_id),
                        member.display_name, content)
    s = settings.current()
    if talk:
        answers = await _ask(guild, "sectarian talk check",
                             ai.first_check(state, judge.sectarian_questions()))
        if answers is None or not judge.escalates(judge.sectarian(answers), s):
            return
    answers = await _ask(guild, "first check", ai.first_check(state, judge.questions()))
    if answers is None:
        return
    screening = judge.screen(answers)
    log.info(f"alert from {member.id}: {screening.top} {screening.top_score:.2f}, "
             f"steering {screening.steering:.2f}")
    if screening.self_harm >= judge.SUPPORT_AT:
        await _support(member)
    route = judge.route(screening, s)
    if route == judge.CLEAR:
        return
    if route == judge.REPORT:
        verdict = judge.first_check_verdict(screening)
    else:
        answer = await _ask(guild, "review", ai.review(judge.review_prompt(state),
                                                       judge.REVIEW_SCHEMA))
        verdict = judge.verdict(answer) if answer else None
        if verdict is None:
            return
    await _report(guild, member, channel, execution.message_id, content, verdict,
                  screening, state)


async def handle_flag(message):
    """A message a member flagged with 🚩 (flags.py). Judged from what the
    message and the conversation say, never from who flagged it. It is
    always reviewed before the admins hear of it: the first check alone
    never reports a flag, since AutoMod saw nothing. When no rule was
    broken, Saheb replies to the message instead."""
    guild, member, channel = message.guild, message.author, message.channel
    if _cooling(member.id, time.time()):
        return
    content = message.content[:1000]
    state = judge.state(await _context(channel, message.id), member.display_name, content)
    answers = await _ask(guild, "first check of a flag",
                         ai.first_check(state, judge.questions()))
    if answers is None:
        return
    screening = judge.screen(answers)
    log.info(f"flag on {member.id}: {screening.top} {screening.top_score:.2f}")
    supported = screening.self_harm >= judge.SUPPORT_AT
    if supported:
        await _support(member)
    verdict = None
    if judge.route(screening, settings.current()) != judge.CLEAR:
        answer = await _ask(guild, "review of a flag",
                            ai.review(judge.review_prompt(state), judge.REVIEW_SCHEMA))
        if answer is None:
            return
        verdict = judge.verdict(answer)
    if verdict is None:
        if not supported:  # no jokes at someone who may be hurting
            await _reply(message, state)
        return
    await _report(guild, member, channel, message.id, content, verdict, screening,
                  state, flagged=True)


def report_embed(member, channel, message_id, content, verdict, screening, flagged=False):
    """What the admins see. The admin channel is private, so the message
    is quoted whatever it says: they need it to decide."""
    blocked = message_id is None
    embed = discord.Embed(
        title=f"Rule {verdict.rule}: {rules.title(verdict.rule)} · {verdict.severity}"[:256],
        description=verdict.explanation, colour=COLOURS[verdict.severity])
    embed.add_field(name="Member", value=f"<@{member.id}>")
    embed.add_field(name="Where", value=(
        f"<#{channel.id}>" if blocked else
        f"https://discord.com/channels/{channel.guild.id}/{channel.id}/{message_id}"))
    embed.add_field(
        name="First check",
        value=f"{screening.top.replace('_', ' ')}: {screening.top_score:.0%} likely")
    embed.add_field(
        name="Found by",
        value=("a member's 🚩, then a second review" if flagged else
               "AutoMod, then the first check alone" if verdict.decided_by == judge.FIRST_CHECK
               else "AutoMod, then a second review because the first check was unsure"),
        inline=False)
    quoted = "||" + discord.utils.escape_markdown(content[:900]) + "||"
    embed.add_field(name="Message" + (" (AutoMod blocked it, so nobody saw it)" * blocked),
                    value=quoted[:1024], inline=False)
    embed.set_footer(text="Saheb took no action. What happens next is your call.")
    return embed


async def _report(guild, member, channel, message_id, content, verdict, screening, state,
                  flagged=False):
    """Ping the admins with the case, then scold in the channel."""
    _reported[member.id] = time.time()
    await config.report(
        guild, call=True,
        embed=report_embed(member, channel, message_id, content, verdict, screening, flagged))
    hidden = message_id is None or scold.hides(verdict)
    try:
        answer = await ai.review(scold.prompt(state, verdict, hidden), scold.SCHEMA)
    except (ai.Unavailable, ai.ProviderError) as e:
        log.warning(f"scolding not written: {e}")
        answer = None
    text = scold.reply(answer, verdict, message_id or member.id)
    pinged = discord.AllowedMentions(everyone=False, roles=False,
                                     users=[discord.Object(member.id)], replied_user=True)
    try:
        if message_id is None:
            await channel.send(f"<@{member.id}> {text}", allowed_mentions=pinged)
        else:
            await channel.send(text, allowed_mentions=pinged,
                               reference=discord.MessageReference(
                                   message_id=message_id, channel_id=channel.id,
                                   fail_if_not_exists=False))
    except discord.HTTPException as e:
        log.warning(f"couldn't scold {member.id}: {e!r}")


async def _reply(message, state):
    """Saheb's answer to a flagged message that broke no rule."""
    try:
        answer = await ai.review(scold.cleared_prompt(state), scold.SCHEMA)
    except (ai.Unavailable, ai.ProviderError) as e:
        log.warning(f"reply to a flag not written: {e}")
        answer = None
    try:
        await message.reply(scold.cleared(answer, message.id), mention_author=False,
                            allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as e:
        log.warning(f"couldn't reply to a flagged message: {e!r}")


async def _support(member):
    now = time.time()
    if now - _supported.get(member.id, 0) < 24 * 60 * 60:
        return
    _supported[member.id] = now
    try:
        await member.send(SUPPORT_LINE)
    except discord.HTTPException:
        pass


async def _paused(guild, why):
    """Tell the admins once that the checks are paused, and why."""
    global _paused_notice
    if _paused_notice == why:
        return
    _paused_notice = why
    await config.report(guild, f"Flagged messages aren't being read: {why}. AutoMod still "
                               "blocks scams, phone numbers, slurs, mass mentions and spam "
                               "in the meantime. The owner sets the key with /ai-key.")


class KeyForm(discord.ui.Modal, title="AI key"):
    key = discord.ui.TextInput(label="OpenRouter API key", placeholder="sk-or-v1-...",
                               min_length=20, max_length=200)
    budget = discord.ui.TextInput(label="Monthly budget in US dollars",
                                  default=f"{ai.DEFAULT_BUDGET:g}", max_length=6)

    async def on_submit(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            budget = float(self.budget.value)
        except ValueError:
            return await interaction.followup.send("The budget must be a number.",
                                                   ephemeral=True)
        try:
            await ai.check_key(self.key.value.strip())
        except ai.ProviderError as e:
            return await interaction.followup.send(
                f"OpenRouter refused that key: {e}", ephemeral=True)
        ai.configure(self.key.value, budget)
        global _paused_notice
        _paused_notice = None
        spent, _ = ai.spending(time.time())
        await interaction.followup.send(
            f"Saved. The AI is on, with a budget of ${budget:.2f} a month "
            f"(${spent:.2f} spent so far this month).", ephemeral=True)


@app_commands.command(name="ai-key",
                      description="Owner only: set the AI key and monthly budget")
@app_commands.default_permissions(administrator=True)
async def ai_key(interaction: discord.Interaction):
    if interaction.guild is None or interaction.user.id != interaction.guild.owner_id:
        return await interaction.response.send_message(
            "Only the server owner can set the AI key, because the owner pays for it.",
            ephemeral=True)
    await interaction.response.send_modal(KeyForm())


async def install(guild):
    """Bring AutoMod's rules in line with the code, alerting the admin
    channel."""
    await automod.install(guild, await config.admin_channel(guild))


def setup(tree):
    """Registers /ai-key. bot.py forwards AutoMod events to
    on_automod_action."""
    tree.add_command(ai_key)
