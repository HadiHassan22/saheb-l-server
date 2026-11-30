from types import SimpleNamespace

import config
import fakes


class Home(fakes.StoreCase):
    def test_the_only_server_is_home(self):
        one = SimpleNamespace(id=1)
        self.assertIs(config.pick_home([one]), one)

    def test_never_guesses_between_two(self):
        self.assertIsNone(config.pick_home([SimpleNamespace(id=1), SimpleNamespace(id=2)]))

    def test_guild_id_wins(self):
        a, b = SimpleNamespace(id=1), SimpleNamespace(id=2)
        config.adopt(1)
        self.assertIs(config.pick_home([a, b], wanted=2), b)
        self.assertIsNone(config.pick_home([a, b], wanted=3))

    def test_the_remembered_server_is_kept(self):
        a, b = SimpleNamespace(id=1), SimpleNamespace(id=2)
        config.adopt(2)
        self.assertIs(config.pick_home([a, b]), b)

    def test_moving_forgets_the_old_servers_ids(self):
        config.adopt(1)
        config.put("admin_channel", 111)
        config.put("greeting_channel", 222)
        config.adopt(1)
        self.assertEqual(config.get("admin_channel"), 111)
        config.adopt(2)
        self.assertEqual(config.home_id(), 2)
        self.assertIsNone(config.get("admin_channel"))
        self.assertIsNone(config.get("greeting_channel"))


class Admins(fakes.StoreCase):
    def test_admin_is_discords_administrator(self):
        self.assertTrue(config.is_admin(fakes.member(admin=True)))
        self.assertFalse(config.is_admin(fakes.member()))
        self.assertFalse(config.is_admin(SimpleNamespace(id=1)))

    def test_the_owner_is_pinged_without_a_role(self):
        mention, allowed = config.ping(fakes.guild(owner_id=99))
        self.assertEqual(mention, "<@99>")
        self.assertFalse(allowed.everyone)

    def test_the_admin_role_is_pinged_when_set(self):
        role = fakes.role(id=42, name="Admin")
        config.put("admin_role", 42)
        mention, allowed = config.ping(fakes.guild(roles=[role]))
        self.assertEqual(mention, "<@&42>")
        self.assertEqual(allowed.roles, [role])

    def test_the_summary_fits_a_message(self):
        for name in ("admin_channel", "admin_role", "greeting_channel", "politics_channel"):
            config.put(name, 10 ** 19)
        self.assertLessEqual(len(config.summary(fakes.guild())), 2000)
