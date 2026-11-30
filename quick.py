"""What Saheb does for any member the moment they ask.

- Personal: it affects only the member asking, who can undo it: joining or
  leaving a role, their nickname, an invite link to bring someone in.
- Light: small shared things: an event, a temporary voice channel, a
  thread, a message in a channel. Done at once, limited per member, and
  noted in the admin channel with who asked.

Roles members can join are the ones an admin marked joinable
(admin_tools.py), and only while they carry no powers: a role that has
since been given any is refused, so asking the bot never hands anyone
power.

Each function returns what to tell the member, or raises Refused.
"""

import re
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import discord
from discord.ext import tasks

import config
import store

BEIRUT = ZoneInfo("Asia/Beirut")
DAY = 24 * 60 * 60
# How many of each a member can do per day.
DAILY = {"invite": 5, "event": 3, "voice": 3, "thread": 10, "post": 5}
EVENTS_EACH, VOICE_EACH, VOICE_TOTAL = 3, 1, 10
VOICE_HOURS, EMPTY_GRACE = 12, 15 * 60
POST_CHARS = 1500  # leaves room under it for who asked, within Discord's 2000
LINK = re.compile(r"<?https?://\S+>?")

# Permissions that let a member act on others or on the server. A role
# holding any of them is never joinable.
POWERS = discord.Permissions(
    administrator=True, manage_guild=True, manage_roles=True, manage_channels=True,
    manage_messages=True, manage_threads=True, manage_nicknames=True,
    manage_webhooks=True, manage_expressions=True, manage_events=True,
    kick_members=True, ban_members=True, moderate_members=True,
    mute_members=True, deafen_members=True, move_members=True,
    mention_everyone=True, view_audit_log=True)


class Refused(Exception):
    """Said to the member as is."""


def _state():
    return store.load("quick", {"used": {}, "events": {}, "voice": {}})


def spend(member_id, kind, now):
    """Count one use of `kind`, or refuse if today's allowance is used."""
    state = _state()
    used = [t for t in state["used"].get(f"{member_id}:{kind}", []) if now - t < DAY]
    if len(used) >= DAILY[kind]:
        raise Refused(f"You've used today's {DAILY[kind]}. Try again tomorrow.")
    state["used"][f"{member_id}:{kind}"] = used + [now]
    store.save("quick", state)


def text_name(name):
    """How Discord would name a text channel: lowercase, dashes for spaces."""
    name = re.sub(r"[^a-z0-9-]", "", re.sub(r"\s+", "-", str(name).strip().lower()))
    return re.sub(r"-{2,}", "-", name).strip("-")[:100]


def find_channel(guild, name):
    """A channel from its name, a #mention or an id."""
    asked = str(name or "").strip()
    mention = re.fullmatch(r"<#(\d+)>|(\d{15,20})", asked)
    if mention:
        return guild.get_channel(int(mention[1] or mention[2]))
    asked = asked.lstrip("#")
    return (discord.utils.get(guild.channels, name=asked)
            or discord.utils.get(guild.channels, name=text_name(asked)))


def find_role(guild, name):
    """A role from its name or an @mention. Never @everyone."""
    asked = str(name or "").strip()
    mention = re.fullmatch(r"<@&(\d+)>", asked)
    if mention:
        role = guild.get_role(int(mention[1]))
    else:
        asked = asked.lstrip("@").lower()
        role = next((r for r in guild.roles if r.name.lower() == asked), None)
    return None if role is None or role.is_default() else role


def members_post_in(guild, channel):
    """True for a text channel everyone can see and post in."""
    if not isinstance(channel, discord.TextChannel):
        return False
    everyone = channel.overwrites_for(guild.default_role)
    return everyone.send_messages is not False and everyone.view_channel is not False


async def note(guild, text):
    """Say in the admin channel what was done and who asked."""
    await config.report(guild, text)


def beirut_time(text, now):
    """A start time written "YYYY-MM-DD HH:MM" in Beirut time, as UTC."""
    try:
        local = datetime.strptime(str(text).strip(), "%Y-%m-%d %H:%M")
    except ValueError:
        raise Refused("Give the start as a date and time, like 2026-10-02 20:00.")
    start = local.replace(tzinfo=BEIRUT).astimezone(timezone.utc)
    if not now + timedelta(minutes=5) <= start <= now + timedelta(days=60):
        raise Refused("An event has to start between five minutes and 60 days from now.")
    return start


# ---------- joinable roles ----------

def joinable_ids():
    return set(store.load("roles", {}).get("joinable", []))


def set_joinable(role_id, joinable):
    ids = joinable_ids()
    ids.add(role_id) if joinable else ids.discard(role_id)
    store.save("roles", {"joinable": sorted(ids)})


def powerless(role):
    """True if holding `role` gives no power over anyone."""
    return not (role.permissions.value & POWERS.value)


def can_join(role):
    """True if members may give themselves `role`: an admin marked it, it
    isn't run by Discord or an integration, and it carries no powers."""
    return (role.id in joinable_ids() and not role.managed and not role.is_default()
            and powerless(role) and role < role.guild.me.top_role)


def joinable_roles(guild):
    return [r for r in guild.roles if can_join(r)]


# ---------- personal ----------

async def join_role(member, name, join=True):
    role = find_role(member.guild, name)
    if role is None or not can_join(role):
        raise Refused("That isn't a role members can join. Ask me to list the roles.")
    if join:
        await member.add_roles(role, reason="Joined by asking")
        return f"You're in {role.name}."
    await member.remove_roles(role, reason="Left by asking")
    return f"You've left {role.name}."


async def set_nickname(member, nickname):
    nickname = str(nickname or "").strip()
    if len(nickname) > 32:
        raise Refused("A nickname can be at most 32 characters.")
    if member.id == member.guild.owner_id:
        raise Refused("Discord doesn't let bots change the server owner's nickname.")
    await member.edit(nick=nickname or None, reason="Asked for it")
    return f"Your nickname is now {nickname}." if nickname else "Your nickname is reset."


async def create_invite(member, channel, uses=1, hours=24):
    """An invite into `channel`, the one the member asked in."""
    spend(member.id, "invite", time.time())
    uses, hours = max(1, min(int(uses), 10)), max(1, min(int(hours), 24))
    invite = await channel.create_invite(
        max_uses=uses, max_age=hours * 3600, unique=True,
        reason=f"Asked for by {member.display_name}")
    await note(member.guild, f"<@{member.id}> made an invite link "
                             f"({uses} use{'s' * (uses > 1)}, {hours} hours).")
    return f"Here's your invite, good for {uses} use{'s' * (uses > 1)} over {hours} hours: {invite.url}"


# ---------- light ----------

async def create_event(member, name, start, hours=2, place="", description=""):
    guild, now = member.guild, datetime.now(timezone.utc)
    begins = beirut_time(start, now)
    hours = max(0.5, min(float(hours), 12))
    state = _state()
    live = [e for e, owner in state["events"].items()
            if owner == member.id and guild.get_scheduled_event(int(e))]
    if len(live) >= EVENTS_EACH:
        raise Refused(f"You already have {EVENTS_EACH} upcoming events.")
    spend(member.id, "event", now.timestamp())
    voice = find_channel(guild, place)
    if isinstance(voice, discord.VoiceChannel):
        where = {"entity_type": discord.EntityType.voice, "channel": voice}
    else:
        where = {"entity_type": discord.EntityType.external,
                 "location": str(place or "To be decided")[:100]}
    event = await guild.create_scheduled_event(
        name=str(name)[:100], start_time=begins, end_time=begins + timedelta(hours=hours),
        description=str(description or "")[:1000], privacy_level=discord.PrivacyLevel.guild_only,
        reason=f"Asked for by {member.display_name}", **where)
    state = _state()
    state["events"][str(event.id)] = member.id
    store.save("quick", state)
    local = begins.astimezone(BEIRUT).strftime("%a %d %b, %H:%M")
    await note(guild, f"<@{member.id}> scheduled **{event.name}** for {local} (Beirut time).")
    return f"Scheduled **{event.name}** for {local} Beirut time: {event.url}"


async def cancel_my_event(member, name):
    guild = member.guild
    event = discord.utils.get(guild.scheduled_events, name=str(name).strip())
    if event is None:
        raise Refused("There's no upcoming event by that name.")
    if _state()["events"].get(str(event.id)) != member.id and not config.is_admin(member):
        raise Refused("You can only cancel events you asked for. Ask an admin for the rest.")
    await event.cancel(reason=f"Cancelled by {member.display_name}")
    await note(guild, f"<@{member.id}> cancelled the event {event.name}.")
    return f"{event.name} is cancelled."


async def create_temp_voice(member, name, hours=3):
    guild, now = member.guild, time.time()
    state = _state()
    mine = [c for c, v in state["voice"].items() if v["owner"] == member.id]
    if len(mine) >= VOICE_EACH:
        raise Refused("You already have a temporary voice channel open.")
    if len(state["voice"]) >= VOICE_TOTAL:
        raise Refused("There are already as many temporary voice channels as allowed.")
    spend(member.id, "voice", now)
    hours = max(1, min(int(hours), VOICE_HOURS))
    # Next to the server's other voice channels, wherever those are.
    beside = guild.voice_channels[0].category if guild.voice_channels else None
    made = await guild.create_voice_channel(
        str(name or f"{member.display_name}'s room")[:100], category=beside,
        reason=f"Temporary, asked for by {member.display_name}")
    state = _state()
    state["voice"][str(made.id)] = {"owner": member.id, "created": now,
                                    "expires": now + hours * 3600}
    store.save("quick", state)
    await note(guild, f"<@{member.id}> opened the temporary voice channel {made.name} "
                      f"for {hours} hours.")
    return (f"{made.mention} is open for {hours} hours. It closes early if it's been "
            "empty for 15 minutes.")


async def start_thread(member, channel, name):
    guild = member.guild
    target = find_channel(guild, channel)
    if not members_post_in(guild, target):
        raise Refused("Threads can only be started in channels members post in.")
    spend(member.id, "thread", time.time())
    thread = await target.create_thread(
        name=str(name)[:100], type=discord.ChannelType.public_thread,
        auto_archive_duration=1440, reason=f"Asked for by {member.display_name}")
    await note(guild, f"<@{member.id}> started the thread {thread.name} in <#{target.id}>.")
    return f"Started {thread.mention}."


async def post_message(member, channel, text):
    """Post `text` in `channel` as the bot, with who asked noted under it.
    It pings no one and carries no links, and only goes where members can
    see and post. An admin's message can go anywhere and keep its links."""
    guild, admin = member.guild, config.is_admin(member)
    target = find_channel(guild, channel)
    if not isinstance(target, discord.TextChannel) or not (
            admin or members_post_in(guild, target)):
        raise Refused("Messages can only go in channels members can see and post in.")
    text = str(text or "").strip() if admin else LINK.sub("", str(text or "")).strip()
    if not text:
        raise Refused("Tell me what to post, without links.")
    if not admin:
        spend(member.id, "post", time.time())
    await target.send(f"{text[:POST_CHARS]}\n-# Asked for by <@{member.id}>",
                      allowed_mentions=discord.AllowedMentions.none())
    await note(guild, f"<@{member.id}> had me post in <#{target.id}>: {text[:POST_CHARS]}")
    return f"Posted in #{target.name}."


# ---------- temporary voice channels close themselves ----------

@tasks.loop(minutes=5)
async def tidy(client):
    await client.wait_until_ready()
    guild = client.get_guild(config.home_id() or 0)
    if guild is None:
        return
    state, now = _state(), time.time()
    for channel_id, room in list(state["voice"].items()):
        channel = guild.get_channel(int(channel_id))
        expired = now > room["expires"]
        abandoned = now - room["created"] > EMPTY_GRACE and channel and not channel.members
        if channel is None or expired or abandoned:
            if channel is not None:
                try:
                    await channel.delete(reason="Temporary voice channel closed")
                except discord.HTTPException:
                    continue
            del state["voice"][channel_id]
    store.save("quick", state)


def setup(client):
    tidy.start(client)
