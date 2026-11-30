import re
from types import SimpleNamespace
from unittest import mock

import discord

import automod
import fakes


class Limits(fakes.StoreCase):
    """Discord's limits on AutoMod rules."""

    def test_rules_fit(self):
        automod.change_words(["x" * 60], add=True)
        planned = automod.plan()
        keyword_rules = [t for _, t, _ in planned
                         if t.type == discord.AutoModRuleTriggerType.keyword]
        self.assertLessEqual(len(keyword_rules), 6)
        for trigger in keyword_rules:
            self.assertLessEqual(len(trigger.keyword_filter), 1000)
            self.assertLessEqual(len(trigger.regex_patterns), 10)
            for word in trigger.keyword_filter:
                self.assertLessEqual(len(word), 60, word)
            for pattern in trigger.regex_patterns:
                self.assertLessEqual(len(pattern), 260, pattern)
                self.assertNotIn("(?=", pattern)
                self.assertNotIn("(?<", pattern)

    def test_names_are_unique_and_short(self):
        names = [name for name, _, _ in automod.plan()]
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            self.assertLessEqual(len(name), 100)

    def test_watch_rules_never_block(self):
        for name, _, block in automod.plan():
            self.assertEqual(block, "block" in name, name)

    def test_block_message_fits(self):
        self.assertLessEqual(len(automod.BLOCK_MESSAGE), 150)


class Words(fakes.StoreCase):
    def test_admins_add_and_remove_watch_words(self):
        automod.change_words(["Batata", " idiot "], add=True)
        self.assertEqual(automod.community_words()["added"], ["batata", "idiot"])
        automod.change_words(["idiot"], add=False)
        english = next(t for n, t, _ in automod.plan() if n.endswith("watch English"))
        self.assertNotIn("idiot", english.keyword_filter)
        added = next(t for n, t, _ in automod.plan() if n.endswith("added by admins"))
        self.assertEqual(added.keyword_filter, ["batata"])

    def test_sectarian_hit_matches_whole_words(self):
        self.assertTrue(automod.sectarian_hit("you ZIONIST"))
        self.assertFalse(automod.sectarian_hit("zionistic"))
        self.assertTrue(automod.sectarian_hit("يا صهيوني"))
        self.assertFalse(automod.sectarian_hit("pass the hummus"))


class Install(fakes.StoreCase):
    def rule(self, name):
        return SimpleNamespace(name=name, edit=mock.AsyncMock(), delete=mock.AsyncMock())

    async def test_copied_rules_are_taken_over_not_duplicated(self):
        """A server made from a template has the bot's rules without its
        prefix, filling every slot: the bot edits those in place."""
        copied = [self.rule(n) for n in (
            "watch English", "watch Arabic", "watch Arabizi", "watch sectarian talk",
            "watch words added by vote", "block scams and phone numbers",
            "block slurs and sexual content", "block mass mentions", "block spam")]
        mine = self.rule("someone's own rule")
        stale = self.rule(automod.PREFIX + "an old rule")
        guild = fakes.guild()
        guild.fetch_automod_rules = mock.AsyncMock(return_value=copied + [mine, stale])
        guild.create_automod_rule = mock.AsyncMock()
        automod.change_words(["batata"], add=True)
        await automod.install(guild, SimpleNamespace(id=9))
        guild.create_automod_rule.assert_not_called()
        for rule in copied:
            rule.edit.assert_awaited_once()
            rule.delete.assert_not_called()
            self.assertTrue(rule.edit.call_args.kwargs["name"].startswith(automod.PREFIX))
        self.assertEqual(copied[2].edit.call_args.kwargs["name"],
                         automod.PREFIX + "watch Libanezy")
        self.assertEqual(copied[0].edit.call_args.kwargs["actions"][-1].channel_id, 9)
        mine.edit.assert_not_called()
        mine.delete.assert_not_called()
        stale.delete.assert_awaited_once()

    async def test_an_empty_server_gets_every_rule(self):
        guild = fakes.guild()
        guild.fetch_automod_rules = mock.AsyncMock(return_value=[])
        guild.create_automod_rule = mock.AsyncMock()
        await automod.install(guild, SimpleNamespace(id=9))
        self.assertEqual(guild.create_automod_rule.await_count, len(automod.plan()))

    def test_the_spaced_out_pattern_still_catches(self):
        pattern = re.compile(automod.ENGLISH_PATTERNS[0])
        for caught in ("n i g g a", "n.i.g.g.e.r", "N1GGAS", "ni99a"):
            self.assertTrue(pattern.search(caught), caught)
        for fine in ("Niger", "Nigeria", "night", "nagging"):
            self.assertFalse(pattern.search(fine), fine)
