from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import mock

import avatars
import config
import fakes
import greetings

MORNING = datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc)


def message(channel_id=5, author_id=1, content="sabaho"):
    return SimpleNamespace(channel=SimpleNamespace(id=channel_id), content=content,
                           attachments=[], reply=mock.AsyncMock(),
                           author=SimpleNamespace(id=author_id, bot=False))


class Greeting(fakes.StoreCase):
    async def test_nobody_is_greeted_until_a_channel_is_set(self):
        said = message()
        await greetings.on_message(said, MORNING)
        said.reply.assert_not_called()

    async def test_once_a_day_in_the_greeting_channel(self):
        config.put("greeting_channel", 5)
        first, again, elsewhere = message(), message(), message(channel_id=6, author_id=2)
        await greetings.on_message(first, MORNING)
        await greetings.on_message(again, MORNING)
        await greetings.on_message(elsewhere, MORNING)
        first.reply.assert_awaited_once_with(greetings.GREETING, mention_author=False)
        again.reply.assert_not_called()
        elsewhere.reply.assert_not_called()

    async def test_the_day_turns_over_in_beirut(self):
        config.put("greeting_channel", 5)
        late = datetime(2026, 12, 1, 22, 30, tzinfo=timezone.utc)  # past midnight in Beirut
        await greetings.on_message(message(), MORNING)
        tomorrow = message()
        await greetings.on_message(tomorrow, late)
        tomorrow.reply.assert_awaited_once()


class Avatar(fakes.StoreCase):
    def test_the_embed_fits(self):
        member = fakes.member(name="x" * 100)
        member.display_avatar = SimpleNamespace(url="https://cdn.example/a.png")
        shown = avatars.embed(member)
        self.assertLessEqual(len(shown.title), 256)
        self.assertEqual(shown.image.url, "https://cdn.example/a.png")
