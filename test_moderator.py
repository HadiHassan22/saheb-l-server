"""The moderation flow reports to the admins and does nothing else."""

from types import SimpleNamespace
from unittest import mock

import discord

import ai
import config
import fakes
import flags
import judge
import moderator
import scold
from test_judge import answers

ALERT = discord.AutoModRuleActionType.send_alert_message
REVIEWED = {"violation": True, "rule": 1, "severity": "serious",
            "explanation": "A targeted insult after being asked to stop."}
NOTHING = {"violation": False, "rule": 0, "severity": "none", "explanation": ""}


class Flow(fakes.StoreCase):
    def setUp(self):
        super().setUp()
        for kept in (moderator._seen, moderator._reported, moderator._supported,
                     moderator._locks, flags._judged, flags._flagged):
            kept.clear()
        moderator._paused_notice = None
        config.adopt(500)
        self.guild = fakes.guild()
        self.member = fakes.member(id=1)
        self.channel = fakes.Channel(guild=self.guild, lines=[("rami", "stop it")])
        self.report = self.patch(config, "report", mock.AsyncMock())
        self.first = self.patch(ai, "first_check", mock.AsyncMock())
        self.review = self.patch(ai, "review", mock.AsyncMock(return_value={"reply": "3ayb!"}))

    def patch(self, target, name, new):
        patcher = mock.patch.object(target, name, new)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def alert(self, content="ya 7mar", message_id=77):
        return SimpleNamespace(
            action=SimpleNamespace(type=ALERT), guild_id=500, guild=self.guild,
            user_id=1, member=self.member, channel=self.channel, channel_id=300,
            message_id=message_id, content=content)

    def assert_no_action(self):
        """Nothing was done to the member: that is the admins' call."""
        self.member.timeout.assert_not_called()
        self.member.kick.assert_not_called()
        self.member.ban.assert_not_called()
        self.member.edit.assert_not_called()
        self.member.add_roles.assert_not_called()
        self.guild.ban.assert_not_called()
        self.guild.kick.assert_not_called()

    async def test_a_sure_first_check_pings_the_admins_and_only_that(self):
        self.first.return_value = answers(harassment=0.95, severity=2.0)
        await moderator.on_automod_action(self.alert())
        self.report.assert_awaited_once()
        self.assertTrue(self.report.call_args.kwargs["call"])
        embed = self.report.call_args.kwargs["embed"]
        self.assertIn("Rule 1", embed.title)
        self.assertIn("no action", embed.footer.text)
        self.assert_no_action()
        self.member.send.assert_not_called()  # no DM either
        # Saheb scolds as a reply to the message, which stays up.
        (text, kwargs), = self.channel.sent
        self.assertIn("3ayb!", text)
        self.assertIn("Passed to the admins", text)
        self.assertEqual(kwargs["reference"].message_id, 77)

    async def test_a_cleared_alert_tells_nobody(self):
        self.first.return_value = answers(harassment=0.05)
        await moderator.on_automod_action(self.alert())
        self.report.assert_not_called()
        self.review.assert_not_called()
        self.assertEqual(self.channel.sent, [])

    async def test_an_unsure_first_check_gets_a_second_look(self):
        self.first.return_value = answers(harassment=0.5)
        self.review.side_effect = [REVIEWED, {"reply": "khalas"}]
        await moderator.on_automod_action(self.alert())
        self.report.assert_awaited_once()
        self.assertIn("second review", self.report.call_args.kwargs["embed"].fields[3].value)
        self.assert_no_action()

    async def test_a_second_look_that_finds_nothing_tells_nobody(self):
        self.first.return_value = answers(harassment=0.5)
        self.review.side_effect = [NOTHING]
        await moderator.on_automod_action(self.alert())
        self.report.assert_not_called()
        self.assertEqual(self.channel.sent, [])

    async def test_a_blocked_message_is_scolded_without_a_reply(self):
        self.first.return_value = answers(scam=0.95, severity=3.0)
        await moderator.on_automod_action(self.alert("free nitro", message_id=None))
        self.report.assert_awaited_once()
        (text, kwargs), = self.channel.sent
        self.assertTrue(text.startswith("<@1> "))
        self.assertNotIn("reference", kwargs)

    async def test_one_message_is_handled_once(self):
        self.first.return_value = answers(harassment=0.95)
        await moderator.on_automod_action(self.alert())
        await moderator.on_automod_action(self.alert())
        self.report.assert_awaited_once()

    async def test_a_burst_from_one_member_pings_once(self):
        self.first.return_value = answers(harassment=0.95)
        await moderator.on_automod_action(self.alert(message_id=77))
        await moderator.on_automod_action(self.alert(message_id=78))
        self.report.assert_awaited_once()

    async def test_another_server_is_ignored(self):
        alert = self.alert()
        alert.guild_id = 12345
        await moderator.on_automod_action(alert)
        self.first.assert_not_called()

    async def test_sectarian_talk_in_its_channel_is_left_alone(self):
        config.put("politics_channel", 300)
        await moderator.on_automod_action(self.alert("zionist"))
        self.first.assert_not_called()

    async def test_mild_sectarian_talk_elsewhere_is_let_through(self):
        self.first.return_value = {"topic": {"noul": 0.9}, "severity": {"score": 1.0}}
        await moderator.on_automod_action(self.alert("zionist"))
        self.assertEqual(self.first.await_count, 1)
        self.report.assert_not_called()

    async def test_self_harm_gets_the_support_line_not_a_report(self):
        self.first.return_value = answers(self_harm=0.9)
        await moderator.on_automod_action(self.alert("I want to die"))
        self.member.send.assert_awaited_once_with(moderator.SUPPORT_LINE)
        self.report.assert_not_called()

    async def test_no_key_tells_the_admins_once(self):
        self.first.side_effect = ai.Unavailable("no AI key has been set")
        await moderator.on_automod_action(self.alert(message_id=1))
        await moderator.on_automod_action(self.alert(message_id=2))
        self.report.assert_awaited_once()
        self.assertFalse(self.report.call_args.kwargs.get("call"))

    def flagged_message(self):
        message = mock.MagicMock(spec=discord.Message)
        message.id, message.guild, message.channel = 88, self.guild, self.channel
        message.author, message.content = self.member, "ya 7mar"
        return message

    async def test_a_flag_is_always_reviewed_before_a_report(self):
        self.first.return_value = answers(harassment=0.95)
        self.review.side_effect = [REVIEWED, {"reply": "khalas"}]
        await moderator.handle_flag(self.flagged_message())
        self.report.assert_awaited_once()
        self.assertIn("🚩", self.report.call_args.kwargs["embed"].fields[3].value)
        self.assert_no_action()

    async def test_a_flag_that_broke_no_rule_gets_a_reply(self):
        self.first.return_value = answers(harassment=0.05)
        message = self.flagged_message()
        await moderator.handle_flag(message)
        self.report.assert_not_called()
        self.assertIn("no rule broken", message.reply.call_args.args[0])


class Texts(fakes.StoreCase):
    def verdict(self, rule=1):
        return judge.Verdict(rule=rule, severity=judge.SERIOUS, explanation="x" * 500,
                             decided_by=judge.REVIEWED)

    def test_the_report_fits_an_embed(self):
        guild = fakes.guild()
        embed = moderator.report_embed(
            fakes.member(), fakes.Channel(guild=guild), 77, "z" * 1000, self.verdict(),
            judge.screen(answers(harassment=0.9)))
        self.assertLessEqual(len(embed.title), 256)
        self.assertLessEqual(len(embed.description), 4096)
        for one in embed.fields:
            self.assertLessEqual(len(one.name), 256)
            self.assertLessEqual(len(one.value), 1024)
        self.assertLessEqual(len(embed), 6000)

    def test_the_scolding_fits_a_message(self):
        for rule in range(1, 9):
            text = scold.reply({"reply": "y" * 5000}, self.verdict(rule), 3)
            self.assertLessEqual(len(text) + len("<@12345678901234567890> "), 2000)
        self.assertLessEqual(len(scold.cleared({"reply": "y" * 5000}, 3)), 2000)

    def test_a_missing_reply_falls_back(self):
        self.assertIn(scold.FALLBACKS[2], scold.reply(None, self.verdict(), 2))
        self.assertIn(scold.CLEARED_FALLBACKS[1], scold.cleared({}, 1))

    def test_no_em_dash_reaches_members(self):
        self.assertNotIn("—", scold.reply({"reply": "a — b"}, self.verdict(), 0))

    def test_a_blocked_message_is_not_hinted_at(self):
        hidden = scold.prompt("state", self.verdict(), hidden=True)
        self.assertIn("Do not mention or hint", hidden)
        self.assertTrue(scold.hides(self.verdict(4)))
        self.assertFalse(scold.hides(self.verdict(1)))
