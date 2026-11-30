from types import SimpleNamespace

import avatars
import fakes


class Avatar(fakes.StoreCase):
    def test_the_embed_fits(self):
        member = fakes.member(name="x" * 100)
        member.display_avatar = SimpleNamespace(url="https://cdn.example/a.png")
        shown = avatars.embed(member)
        self.assertLessEqual(len(shown.title), 256)
        self.assertEqual(shown.image.url, "https://cdn.example/a.png")
