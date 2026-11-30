from unittest import mock

import discord

import config
import fakes
import quick


class Roles(fakes.StoreCase):
    def setUp(self):
        super().setUp()
        self.role = fakes.role(id=10, name="Gamer")
        self.power = fakes.role(id=11, name="Mod",
                                permissions=discord.Permissions(kick_members=True))
        self.guild = fakes.guild(roles=[self.role, self.power])
        self.member = fakes.member()
        self.member.guild = self.guild

    async def test_members_join_a_role_an_admin_opened(self):
        quick.set_joinable(10, True)
        self.assertEqual(await quick.join_role(self.member, "gamer"), "You're in Gamer.")
        self.member.add_roles.assert_awaited_once()
        await quick.join_role(self.member, "@Gamer", join=False)
        self.member.remove_roles.assert_awaited_once()

    async def test_a_role_nobody_opened_is_refused(self):
        with self.assertRaises(quick.Refused):
            await quick.join_role(self.member, "Gamer")
        self.member.add_roles.assert_not_called()

    async def test_a_role_with_powers_is_never_joinable(self):
        quick.set_joinable(11, True)
        self.assertFalse(quick.can_join(self.power))
        with self.assertRaises(quick.Refused):
            await quick.join_role(self.member, "Mod")
        self.assertEqual(quick.joinable_roles(self.guild), [])

    async def test_a_role_above_the_bot_is_not_joinable(self):
        high = fakes.role(id=12, name="High", position=99)
        high.guild = self.guild
        quick.set_joinable(12, True)
        self.assertFalse(quick.can_join(high))

    def test_every_power_counts(self):
        for name in ("administrator", "manage_roles", "ban_members", "moderate_members",
                     "mention_everyone", "manage_messages"):
            self.assertFalse(quick.powerless(
                fakes.role(permissions=discord.Permissions(**{name: True}))), name)
        self.assertTrue(quick.powerless(
            fakes.role(permissions=discord.Permissions(send_messages=True))))


class Personal(fakes.StoreCase):
    async def test_nickname_limits(self):
        member = fakes.member()
        member.guild = fakes.guild()
        with self.assertRaises(quick.Refused):
            await quick.set_nickname(member, "x" * 33)
        await quick.set_nickname(member, "Abu Karim")
        member.edit.assert_awaited_once()

    def test_daily_allowance(self):
        for _ in range(quick.DAILY["invite"]):
            quick.spend(1, "invite", 1000)
        with self.assertRaises(quick.Refused):
            quick.spend(1, "invite", 1000)
        quick.spend(1, "invite", 1000 + quick.DAY + 1)

    def test_text_name(self):
        self.assertEqual(quick.text_name("  Movie  Night! "), "movie-night")

    def test_event_times_are_beirut(self):
        from datetime import datetime, timezone
        now = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        self.assertEqual(quick.beirut_time("2026-12-02 20:00", now).hour, 18)
        with self.assertRaises(quick.Refused):
            quick.beirut_time("tomorrow", now)


class Posting(fakes.StoreCase):
    def setUp(self):
        super().setUp()
        self.guild = fakes.guild()
        self.target = mock.MagicMock(spec=discord.TextChannel)
        self.target.id, self.target.name = 5, "general"
        self.target.overwrites_for.return_value = discord.PermissionOverwrite()
        self.guild.channels = [self.target]
        patcher = mock.patch.object(config, "report", mock.AsyncMock())
        patcher.start()
        self.addCleanup(patcher.stop)

    def member(self, admin=False):
        member = fakes.member(admin=admin)
        member.guild = self.guild
        return member

    async def test_a_members_post_pings_nobody_and_loses_its_links(self):
        await quick.post_message(self.member(), "general", "hi @everyone https://x.example/a")
        text = self.target.send.call_args.args[0]
        self.assertNotIn("https://", text)
        self.assertIn("Asked for by <@1>", text)
        allowed = self.target.send.call_args.kwargs["allowed_mentions"]
        self.assertFalse(allowed.everyone)
        self.assertLessEqual(len("x" * quick.POST_CHARS + "\n-# Asked for by <@" + "9" * 20 + ">"),
                             2000)

    async def test_members_cant_post_in_a_closed_channel(self):
        self.target.overwrites_for.return_value = discord.PermissionOverwrite(
            send_messages=False)
        with self.assertRaises(quick.Refused):
            await quick.post_message(self.member(), "general", "hi")
        await quick.post_message(self.member(admin=True), "general", "hi")
        self.target.send.assert_awaited_once()
