"""What Saheb does for an admin the moment they ask: channels, roles,
emojis, stickers and sounds, members, pins, the watch words and the
moderation settings.

Whether the asker is an admin is checked in code before any of this is
offered (assistant.py, config.is_admin), never decided by the model.
Everything done is noted in the admin channel with who asked.

Two things are left to Discord's own settings on purpose. Nothing here
deletes a channel, because its history is lost for good and a chat
message is too easy to misread. And nothing here hands out power: roles
the bot makes carry no permissions, and it only gives, edits or deletes
roles that carry none.

Each function takes the asking admin and the tool's arguments, and returns
what to tell them, or raises quick.Refused.
"""

import io
import re
from datetime import timedelta

import discord

import automod
import config
import quick
import settings
import store

EMOJI_NAME = re.compile(r"^[A-Za-z0-9_]{2,32}$")
MESSAGE_LINK = re.compile(r"discord(?:app)?\.com/channels/(\d+)/(\d+)/(\d+)")
MAX_EMOJI_BYTES, MAX_STICKER_BYTES, MAX_SOUND_BYTES = 256 * 1024, 512 * 1024, 512 * 1024
MAX_TIMEOUT_MINUTES = 28 * 24 * 60  # Discord's own limit

CHANNEL_CHANGES = ("create_channel", "rename_channel", "set_topic", "set_slowmode",
                   "create_category", "rename_category")
ROLE_CHANGES = ("create_role", "edit_role", "delete_role", "give_role", "take_role",
                "give_role_to_all")
EXPRESSION_CHANGES = ("add_emoji", "remove_emoji", "add_sticker", "remove_sticker",
                      "add_sound", "remove_sound")
MEMBER_CHANGES = ("kick", "ban", "unban", "timeout", "remove_timeout", "rename")
PIN_CHANGES = ("pin", "unpin")
WORD_CHANGES = ("add", "remove")

Refused = quick.Refused


def member_id(text):
    """A member id from a mention or a bare id, else None."""
    digits = re.sub(r"[<@!>\s]", "", str(text or ""))
    return int(digits) if digits.isdigit() else None


def _colour(value):
    """A discord.Colour from "#RRGGBB", or None."""
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(value or "").strip())
    return discord.Colour(int(match[1], 16)) if match else None


def _why(admin, args):
    reason = str(args.get("reason") or "").strip()
    return f"Asked for by {admin.display_name}" + (f": {reason}" if reason else "")[:400]


async def _member(guild, args):
    """The member the tool is about, who the bot can act on."""
    target = member_id(args.get("member"))
    member = guild.get_member(target) if target else None
    if member is None:
        raise Refused("Mention the member (@name) so there's no doubt who is meant.")
    return member


def _actable(guild, member):
    if member.id in (guild.owner_id, guild.me.id) or member.top_role >= guild.me.top_role:
        raise Refused("That member's role is above mine, so I can't act on them.")


def _channel(guild, name, kind=discord.abc.GuildChannel):
    found = quick.find_channel(guild, name)
    if not isinstance(found, kind):
        raise Refused(f"There's no such channel: {name}.")
    return found


def _harmless_role(guild, name):
    """A role the bot may give, edit or delete: one with no powers."""
    role = quick.find_role(guild, name)
    if role is None:
        raise Refused(f"There's no role called {name}.")
    if role.managed or role >= guild.me.top_role:
        raise Refused(f"I can't change {role.name}: it's above my role or run by Discord.")
    if not quick.powerless(role):
        raise Refused(f"{role.name} carries powers, so I leave it to Discord's own settings.")
    return role


# ---------- channels ----------

async def channel_change(admin, args, attachments=()):
    guild, change, why = admin.guild, args["change"], _why(admin, args)
    name = str(args.get("name") or "").strip()
    if change == "create_category":
        if not 1 <= len(name) <= 100:
            raise Refused("A category needs a name of up to 100 characters.")
        await guild.create_category(name, reason=why)
        said = f"the category {name} exists"
    elif change == "rename_category":
        category = discord.utils.get(guild.categories, name=str(args.get("category") or ""))
        if category is None or not 1 <= len(name) <= 100:
            raise Refused("Name the category, and what to call it.")
        await category.edit(name=name, reason=why)
        said = f"the category is now {name}"
    elif change == "create_channel":
        kind = args.get("channel_type") or "text"
        name = quick.text_name(name) if kind == "text" else name[:100]
        if not name:
            raise Refused("A channel needs a name.")
        category = discord.utils.get(guild.categories, name=str(args.get("category") or ""))
        if kind == "voice":
            made = await guild.create_voice_channel(name, category=category, reason=why)
        elif kind == "stage":
            made = await guild.create_stage_channel(name, category=category, reason=why)
        else:
            made = await guild.create_text_channel(
                name, category=category, topic=str(args.get("topic") or "")[:1024] or None,
                reason=why)
        said = f"{made.mention} is open"
    else:
        target = _channel(guild, args.get("channel"))
        if change == "rename_channel":
            new = quick.text_name(name) if isinstance(target, discord.TextChannel) else name[:100]
            if not new:
                raise Refused("Say what to call it.")
            await target.edit(name=new, reason=why)
            said = f"{target.mention} is renamed"
        elif not isinstance(target, discord.TextChannel):
            raise Refused("Only a text channel has a topic or slowmode.")
        elif change == "set_topic":
            await target.edit(topic=str(args.get("topic") or "")[:1024] or None, reason=why)
            said = f"{target.mention} has its new topic"
        else:
            seconds = int(args.get("slowmode") or 0)
            if not 0 <= seconds <= 21600:
                raise Refused("Slowmode is between 0 and 21600 seconds.")
            await target.edit(slowmode_delay=seconds, reason=why)
            said = f"{target.mention} has {seconds} seconds of slowmode"
    await quick.note(guild, f"<@{admin.id}> had me change channels: {said}.")
    return f"Done: {said}."


# ---------- roles ----------

async def role_change(admin, args, attachments=()):
    guild, change, why = admin.guild, args["change"], _why(admin, args)
    if change == "create_role":
        name = str(args.get("name") or "").strip()
        if not 1 <= len(name) <= 100:
            raise Refused("A role needs a name of up to 100 characters.")
        if quick.find_role(guild, name) is not None:
            raise Refused(f"There's already a role called {name}.")
        joinable = args.get("joinable", True) is not False
        role = await guild.create_role(
            name=name, permissions=discord.Permissions.none(),
            colour=_colour(args.get("color")) or discord.Colour.default(),
            mentionable=joinable, reason=why)
        quick.set_joinable(role.id, joinable)
        said = f"the role {role.name} exists" + (", and members can join it" * joinable)
    elif change == "give_role_to_all":
        return await _give_to_all(admin, _harmless_role(guild, args.get("role")), why)
    else:
        role = _harmless_role(guild, args.get("role"))
        if change == "delete_role":
            await role.delete(reason=why)
            quick.set_joinable(role.id, False)
            said = f"the role {role.name} is deleted"
        elif change == "edit_role":
            edits = {}
            if args.get("name"):
                edits["name"] = str(args["name"]).strip()[:100]
            if _colour(args.get("color")):
                edits["colour"] = _colour(args["color"])
            if edits:
                await role.edit(reason=why, **edits)
            if isinstance(args.get("joinable"), bool):
                quick.set_joinable(role.id, args["joinable"])
            said = f"the role {edits.get('name', role.name)} is updated" + (
                "" if not isinstance(args.get("joinable"), bool) else
                ", and members can join it" if args["joinable"] else
                ", and members can no longer join it")
        else:
            member = await _member(guild, args)
            if change == "give_role":
                await member.add_roles(role, reason=why)
                said = f"<@{member.id}> has the role {role.name}"
            else:
                await member.remove_roles(role, reason=why)
                said = f"<@{member.id}> no longer has the role {role.name}"
    await quick.note(guild, f"<@{admin.id}> had me change roles: {said}.")
    return f"Done: {said}."


async def _give_to_all(admin, role, why):
    guild, given, missed = admin.guild, 0, 0
    for one in guild.members:
        if one.bot or role in one.roles:
            continue
        try:
            await one.add_roles(role, reason=why)
            given += 1
        except discord.HTTPException:
            missed += 1
    await quick.note(guild, f"<@{admin.id}> had me give every member the role "
                            f"{role.name} ({given} newly given it).")
    said = (f"Everyone already has {role.name}." if not given and not missed
            else f"Done: {role.name} is now on {given} more member{'s' * (given != 1)}.")
    if missed:
        said += f" Left out {missed} member{'s' * (missed != 1)} I can't act on."
    return said


async def depress(admin, args, attachments=()):
    """Give a member the role "depress": a running joke, with no powers,
    that nobody can join. Its id is kept, so renaming it doesn't make
    another."""
    guild = admin.guild
    target = await _member(guild, args)
    role = guild.get_role(store.load("depress", {}).get("role") or 0)
    if role is None:
        role = await guild.create_role(name="depress", permissions=discord.Permissions.none(),
                                       reason=_why(admin, args))
        store.save("depress", {"role": role.id})
    if role in target.roles:
        return f"{target.display_name} already has the {role.name} role."
    await target.add_roles(role, reason=_why(admin, args))
    await quick.note(guild, f"<@{admin.id}> had me give <@{target.id}> the {role.name} role.")
    return f"Done: {target.display_name} has the {role.name} role."


# ---------- emojis, stickers and sounds ----------

async def _attached(attachments, number, kind, limit):
    """The bytes of the attachment numbered `number`, an image or a sound."""
    word = "sound file" if kind == "audio/" else "image"
    if not isinstance(number, int) or not 1 <= number <= len(attachments):
        raise Refused(f"Attach the {word} to your message, or tag me in a reply to the "
                      "message that has it.")
    attachment = attachments[number - 1]
    if not (attachment.content_type or "").startswith(kind):
        raise Refused(f"That attachment isn't a {word}.")
    if attachment.size > limit:
        raise Refused(f"That {word} is too big; the limit is {limit // 1024} KB.")
    return await attachment.read()


async def expression_change(admin, args, attachments=()):
    guild, change, why = admin.guild, args["change"], _why(admin, args)
    name = str(args.get("name") or "").strip().strip(":")
    number = args.get("attachment", 1)
    if change == "add_emoji":
        if not EMOJI_NAME.match(name):
            raise Refused("An emoji name is 2 to 32 letters, digits or underscores.")
        if len(guild.emojis) >= guild.emoji_limit:
            raise Refused("The server has no emoji slots left.")
        image = await _attached(attachments, number, "image/", MAX_EMOJI_BYTES)
        await guild.create_custom_emoji(name=name, image=image, reason=why)
        said = f":{name}: is added"
    elif change == "add_sticker":
        if not 2 <= len(name) <= 30:
            raise Refused("A sticker name is 2 to 30 characters.")
        if len(guild.stickers) >= guild.sticker_limit:
            raise Refused("The server has no sticker slots left.")
        image = await _attached(attachments, number, "image/", MAX_STICKER_BYTES)
        await guild.create_sticker(
            name=name, description=name, emoji=name,
            file=discord.File(io.BytesIO(image), filename="sticker.png"), reason=why)
        said = f"the sticker {name} is added"
    elif change == "add_sound":
        if not 2 <= len(name) <= 32:
            raise Refused("A sound name is 2 to 32 characters.")
        sound = await _attached(attachments, number, "audio/", MAX_SOUND_BYTES)
        await guild.create_soundboard_sound(name=name, sound=sound, reason=why)
        said = f"the sound {name} is on the soundboard"
    else:
        kept = {"remove_emoji": guild.emojis, "remove_sticker": guild.stickers,
                "remove_sound": guild.soundboard_sounds}[change]
        found = discord.utils.get(kept, name=name)
        if found is None:
            raise Refused(f"There's nothing called {name} to remove.")
        await found.delete(reason=why)
        said = f"{name} is removed"
    await quick.note(guild, f"<@{admin.id}> had me change the server's expressions: {said}.")
    return f"Done: {said}."


# ---------- members ----------

async def member_change(admin, args, attachments=()):
    guild, change, why = admin.guild, args["change"], _why(admin, args)
    if change == "unban":
        target = member_id(args.get("member"))
        if target is None:
            raise Refused("Give the member's mention or id.")
        try:
            await guild.unban(discord.Object(target), reason=why)
        except discord.NotFound:
            raise Refused("That member isn't banned.")
        said = f"<@{target}> is unbanned"
    else:
        member = await _member(guild, args)
        if change == "rename":
            if member.id == guild.owner_id:
                raise Refused("Discord doesn't let bots change the server owner's nickname.")
            nickname = str(args.get("nickname") or "").strip()
            if len(nickname) > 32:
                raise Refused("A nickname can be at most 32 characters.")
            await member.edit(nick=nickname or None, reason=why)
            said = (f"<@{member.id}>'s nickname is now {nickname}" if nickname
                    else f"<@{member.id}>'s nickname is reset")
        else:
            _actable(guild, member)
            if change == "timeout":
                minutes = int(args.get("minutes") or 10)
                if not 1 <= minutes <= MAX_TIMEOUT_MINUTES:
                    raise Refused(f"A timeout is between 1 and {MAX_TIMEOUT_MINUTES} minutes.")
                await member.timeout(timedelta(minutes=minutes), reason=why)
                said = f"<@{member.id}> is timed out for {minutes} minutes"
            elif change == "remove_timeout":
                await member.timeout(None, reason=why)
                said = f"<@{member.id}>'s timeout is lifted"
            elif change == "ban":
                await guild.ban(member, reason=why, delete_message_seconds=0)
                said = f"<@{member.id}> is banned"
            else:
                await guild.kick(member, reason=why)
                said = f"<@{member.id}> is removed from the server"
    reason = str(args.get("reason") or "").strip()
    await quick.note(guild, f"<@{admin.id}> had me act on a member: {said}."
                            + (f" Reason: {reason[:500]}" if reason else ""))
    return f"Done: {said}."


# ---------- pins ----------

async def pin_change(admin, args, attachments=()):
    guild = admin.guild
    match = MESSAGE_LINK.search(str(args.get("link") or ""))
    if match is None or int(match[1]) != guild.id:
        raise Refused("Paste the link to the message (right-click it, Copy Message Link).")
    target = guild.get_channel_or_thread(int(match[2]))
    if target is None:
        raise Refused("I can't find that channel.")
    try:
        message = await target.fetch_message(int(match[3]))
    except discord.NotFound:
        raise Refused("That message isn't in that channel.")
    if args["change"] == "pin":
        await message.pin(reason=_why(admin, args))
        said = f"the message in <#{target.id}> is pinned"
    else:
        await message.unpin(reason=_why(admin, args))
        said = f"the message in <#{target.id}> is unpinned"
    await quick.note(guild, f"<@{admin.id}> had me change pins: {said}.")
    return f"Done: {said}."


# ---------- moderation ----------

async def watch_words(admin, args, attachments=()):
    """Words AutoMod passes to the first check. What it blocks outright
    stays as it is."""
    guild, add = admin.guild, args["change"] == "add"
    asked = [str(w).strip() for w in args.get("words") or [] if str(w).strip()]
    if not asked or any(len(w) > 60 for w in asked):
        raise Refused("Give the words, each at most 60 characters.")
    if add and len(automod.community_words()["added"]) + len(asked) > 1000:
        raise Refused("AutoMod holds at most 1000 added words.")
    words = automod.change_words(asked, add)
    await automod.install(guild, await config.admin_channel(guild))
    said = f"{'now watches' if add else 'no longer watches'} {', '.join(words)}"
    await quick.note(guild, f"<@{admin.id}> had me change the watch words: AutoMod {said}.")
    return f"Done: AutoMod {said}."


async def set_setting(admin, args, attachments=()):
    name, value = str(args.get("setting")), int(args["value"])
    problem = settings.check(name, value)
    if problem is None and name in ("report_percent", "review_percent"):
        now = {**settings.current(), name: value}
        if now["review_percent"] > now["report_percent"]:
            problem = "the second look can't start above where a report is made on its own"
    if problem:
        raise Refused(problem[0].upper() + problem[1:] + ".")
    settings.apply(name, value)
    said = f"{settings.SETTINGS[name]['label']}: {settings.describe(name, value)}"
    await quick.note(admin.guild, f"<@{admin.id}> had me change a setting. {said}.")
    return f"Done. {said}."
