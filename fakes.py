"""Stand-ins for Discord in the tests: no network, no server, no keys."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import discord

import store


class StoreCase(unittest.IsolatedAsyncioTestCase):
    """A test whose store is an empty temporary directory."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patch = mock.patch.object(store, "DATA_DIR", Path(folder.name))
        patch.start()
        self.addCleanup(patch.stop)


def role(id=10, name="Gamer", permissions=None, position=1, managed=False):
    made = mock.MagicMock(spec=discord.Role)
    made.id, made.name, made.managed, made.position = id, name, managed, position
    made.permissions = permissions or discord.Permissions.none()
    made.mention = f"<@&{id}>"
    made.is_default.return_value = False
    made.__lt__ = lambda self, other: self.position < other.position
    made.__ge__ = lambda self, other: self.position >= other.position
    return made


def member(id=1, name="Karim", admin=False, roles=(), top=1):
    made = mock.MagicMock(spec=discord.Member)
    made.id, made.display_name, made.bot = id, name, False
    made.guild_permissions = discord.Permissions(administrator=admin)
    made.roles = list(roles)
    made.top_role = role(id=900 + id, name="top", position=top)
    return made


def guild(id=500, owner_id=99, roles=(), members=()):
    made = mock.MagicMock(spec=discord.Guild)
    made.id, made.owner_id, made.name = id, owner_id, "Home"
    made.roles, made.members = list(roles), list(members)
    made.me = member(id=7, name="Saheb", top=50)
    made.get_role.side_effect = lambda i: next((r for r in made.roles if r.id == i), None)
    made.get_member.side_effect = lambda i: next((m for m in made.members if m.id == i), None)
    made.get_channel.return_value = None
    for one in list(roles):
        one.guild = made
    for one in list(members):
        one.guild = made
    return made


class Channel:
    """A text channel with a history and a record of what was sent."""

    def __init__(self, id=300, guild=None, lines=()):
        self.id, self.guild, self.sent, self.lines = id, guild, [], list(lines)
        self.parent_id = None

    async def history(self, limit=None, before=None):
        for author, text in reversed(self.lines):
            yield SimpleNamespace(content=text, attachments=[],
                                  author=SimpleNamespace(display_name=author))

    async def send(self, content=None, **kwargs):
        self.sent.append((content, kwargs))
        return SimpleNamespace(id=1)
