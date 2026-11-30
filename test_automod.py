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
