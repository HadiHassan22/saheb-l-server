"""Which server the bot runs, and where in it things go.

Nothing about the server is written into the code: no server id, no
channel id, no role id. The bot learns them when it runs and keeps them by
id in the store, so moving to another server needs no code change.

- Home: the one server the bot works in. GUILD_ID in the environment names
  it; without that, the bot remembers the server it was first in. Events
  from any other server are ignored.
- The admin channel: a private channel where AutoMod sends its alerts and
  the bot reports to the admins. The bot makes one ("saheb-admin") if none
  is set; /setup points it at another.
- The admin role: who a report pings. Without one, the owner is pinged.
- Admins: anyone with Discord's Administrator permission, the owner
  included. Discord decides that, never the model and never this file.
"""

import logging

import discord
from discord import app_commands

import store

log = logging.getLogger("config")

ADMIN_CHANNEL_NAME = "saheb-admin"
# What /setup can point somewhere, and what it can clear again.
CHANNELS = ("admin_channel", "greeting_channel", "politics_channel")
CLEARABLE = ("admin_role", "greeting_channel", "politics_channel")


def _saved():
    return store.load("config", {})


def get(name):
    """A stored id, or None."""
    return _saved().get(name)


def put(name, value):
    saved = _saved()
    if value is None:
        saved.pop(name, None)
    else:
        saved[name] = value
    store.save("config", saved)


def home_id():
    return get("home")


def adopt(guild_id):
    """Make `guild_id` home. Ids kept for another server mean nothing in
    this one, so they are forgotten."""
    if home_id() != guild_id:
        store.save("config", {"home": guild_id})


def pick_home(guilds, wanted=None):
    """The server to run, from the ones the bot is in: the one GUILD_ID
    names, else the one remembered, else the only one. None when there is
    no telling, so the bot never guesses between two servers."""
    by_id = {g.id: g for g in guilds}
    if wanted:
        return by_id.get(wanted)
    if home_id() in by_id:
        return by_id[home_id()]
    return guilds[0] if len(guilds) == 1 else None


def is_admin(member):
    """True for a member with Discord's Administrator permission."""
    permissions = getattr(member, "guild_permissions", None)
    return bool(permissions and permissions.administrator)


def admin_role(guild):
    return guild.get_role(get("admin_role") or 0)


def channel(guild, name):
    """One of CHANNELS, or None when it isn't set or no longer exists."""
    return guild.get_channel(get(name) or 0)


async def admin_channel(guild):
    """The admin channel, made if it's missing: hidden from everyone but
    the bot, the admin role and, as always, Administrators."""
    found = channel(guild, "admin_channel")
    if found is not None:
        return found
    hidden = {guild.default_role: discord.PermissionOverwrite(view_channel=False),
              guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True)}
    role = admin_role(guild)
    if role is not None:
        hidden[role] = discord.PermissionOverwrite(view_channel=True)
    found = await guild.create_text_channel(
        ADMIN_CHANNEL_NAME, overwrites=hidden,
        topic="AutoMod alerts and Saheb's reports to the admins.",
        reason="Saheb l Server reports to the admins here")
    put("admin_channel", found.id)
    return found


def ping(guild):
    """(mention, allowed_mentions) for calling the admins: the admin role,
    or the owner when no role is set."""
    role = admin_role(guild)
    if role is not None:
        return role.mention, discord.AllowedMentions(everyone=False, users=False, roles=[role])
    return f"<@{guild.owner_id}>", discord.AllowedMentions(
        everyone=False, roles=False, users=[discord.Object(guild.owner_id)])


async def report(guild, text=None, embed=None, call=False):
    """Post in the admin channel, pinging the admins when `call` is set.
    Returns the message, or None if it couldn't be posted."""
    mention, allowed = ping(guild) if call else ("", discord.AllowedMentions.none())
    content = f"{mention} {text or ''}".strip()[:2000] or None
    try:
        target = await admin_channel(guild)
        return await target.send(content, embed=embed, allowed_mentions=allowed)
    except discord.HTTPException as e:
        log.warning(f"couldn't post in the admin channel: {e!r}")
        return None


def summary(guild):
    """The setup as /setup shows it."""
    def shown(name, kind):
        found = get(name)
        return f"<{kind}{found}>" if found else "not set"
    return (f"Admin channel: {shown('admin_channel', '#')}\n"
            f"Admin role (pinged on a report): {shown('admin_role', '@&')}"
            + ("" if get("admin_role") else ", so the owner is pinged") + "\n"
            f"Greeting channel: {shown('greeting_channel', '#')}\n"
            f"Politics channel (sectarian talk is never flagged in it): "
            f"{shown('politics_channel', '#')}")


def setup(tree, on_change):
    """Registers /setup. `on_change(guild)` runs after the admin channel
    moves, so AutoMod's alerts follow it."""

    @tree.command(name="setup", description="Admins: where Saheb reports, who it pings, "
                                            "and its channels")
    @app_commands.default_permissions(administrator=True)
    @app_commands.describe(
        admin_channel="Where AutoMod alerts and Saheb's reports go",
        admin_role="The role Saheb pings on a report",
        greeting_channel="Where the daily greeting is said",
        politics_channel="Where sectarian and political talk is never flagged",
        clear="Unset one of these")
    @app_commands.choices(clear=[app_commands.Choice(name=n.replace("_", " "), value=n)
                                 for n in CLEARABLE])
    async def setup_command(interaction: discord.Interaction,
                            admin_channel: discord.TextChannel = None,
                            admin_role: discord.Role = None,
                            greeting_channel: discord.TextChannel = None,
                            politics_channel: discord.TextChannel = None,
                            clear: app_commands.Choice[str] = None):
        if not is_admin(interaction.user):
            return await interaction.response.send_message(
                "Only an admin can change the setup.", ephemeral=True)
        await interaction.response.defer(ephemeral=True, thinking=True)
        for name, value in (("admin_channel", admin_channel), ("admin_role", admin_role),
                            ("greeting_channel", greeting_channel),
                            ("politics_channel", politics_channel)):
            if value is not None:
                put(name, value.id)
        if clear is not None:
            put(clear.value, None)
        if admin_channel is not None:
            await on_change(interaction.guild)
        await interaction.followup.send(summary(interaction.guild), ephemeral=True)
