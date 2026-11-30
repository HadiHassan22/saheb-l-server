"""Saheb l Server: connects to Discord, finds its server, loads each
feature and routes Discord's events to them. See README.md.

It runs one server, its home (config.py). It changes nothing in a server
on arrival beyond its own AutoMod rules and one private channel for the
admins, and it ignores every other server it is in.
"""

import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import discord
from discord import app_commands
from dotenv import load_dotenv

HERE = Path(__file__).parent
load_dotenv(HERE / ".env")

import avatars  # noqa: E402  (store.py reads its directory from the environment)
import chat  # noqa: E402
import config  # noqa: E402
import flags  # noqa: E402
import greetings  # noqa: E402
import health  # noqa: E402
import moderator  # noqa: E402
import quick  # noqa: E402

log = logging.getLogger("bot")

TOKEN = (os.environ.get("DISCORD_TOKEN") or "").strip()
# The server to run. Optional while the bot is in one server only.
GUILD_ID = int((os.environ.get("GUILD_ID") or "0").strip() or 0)


class Bot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        # Privileged: switch it on in the developer portal (Bot -> Message
        # Content Intent). It lets the bot read a message AutoMod or a
        # member's 🚩 flagged and the few before it, and answer messages
        # that tag it or reply to it. Other messages are never read; the
        # daily greeting only notices who posted, never what they said.
        intents.message_content = True
        # Privileged too (Bot -> Server Members Intent): finding a member
        # an admin names, and giving a role to every member.
        intents.members = True
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.started_at = datetime.now(timezone.utc)
        self.home = None

    async def setup_hook(self):
        await health.serve(self)
        config.setup(self.tree, moderator.install)
        moderator.setup(self.tree)
        avatars.setup(self.tree)
        quick.setup(self)

    async def on_ready(self):
        log.info(f"logged in as {self.user} ({self.user.id}), commit {health.COMMIT}")
        if self.home is None:
            await self.find_home()

    async def on_guild_join(self, guild):
        if self.home is None:
            await self.find_home()

    async def find_home(self):
        home = config.pick_home(self.guilds, GUILD_ID)
        if home is None:
            return log.warning(
                "no server to run: invite the bot to one, or set GUILD_ID to the "
                "server's id when it is in several"
                + (f" (GUILD_ID {GUILD_ID} isn't one it is in)" if GUILD_ID else ""))
        self.home = home
        config.adopt(home.id)
        try:
            await moderator.install(home)
        except discord.HTTPException as e:
            # Commands are still worth syncing; the next start retries.
            log.error(f"AutoMod's rules could not be installed: {e!r}")
        # Commands go to the home server alone, where they appear at once,
        # and nowhere globally, or they would show up twice.
        self.tree.copy_global_to(guild=home)
        await self.tree.sync(guild=home)
        self.tree.clear_commands(guild=None)
        await self.tree.sync()
        log.info(f"running {home.name} ({home.id})")

    async def on_automod_action(self, execution):
        await moderator.on_automod_action(execution)

    async def on_raw_reaction_add(self, payload):
        await flags.on_reaction(payload, self)

    async def on_message(self, message):
        if self.home is None or message.guild is None or message.guild.id != self.home.id:
            return
        await greetings.on_message(message)
        await chat.on_message(message)


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit(
            "DISCORD_TOKEN is not set. Locally it goes in a .env file next to "
            "bot.py; on Railway it is a service variable. It is the bot token "
            "from the Discord developer portal."
        )
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    logging.getLogger("discord").setLevel(logging.WARNING)
    Bot().run(TOKEN, log_handler=None)
