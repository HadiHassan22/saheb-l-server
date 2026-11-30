from unittest import mock

import ai
import fakes


class Budget(fakes.StoreCase):
    def test_no_key_pauses_the_ai(self):
        with mock.patch.dict("os.environ", {"OPENROUTER_API_KEY": ""}):
            with self.assertRaises(ai.Unavailable):
                ai._ready(0)

    def test_a_spent_budget_pauses_it_until_next_month(self):
        ai.configure("sk-or-v1-test", 1)
        ai._spend(1.5, 0)
        with self.assertRaises(ai.Unavailable):
            ai._ready(0)
        ai._ready(40 * 86400)

    def test_what_openrouter_billed_is_what_counts(self):
        ai.configure("sk-or-v1-test", 10)
        ai._bill(ai.CHAT, {"cost": 0.25, "prompt_tokens": 10 ** 9}, 0)
        self.assertEqual(ai.spending(0)[0], 0.25)
        ai._bill(ai.REVIEWER, {"prompt_tokens": 1_000_000, "completion_tokens": 0}, 0)
        self.assertEqual(ai.spending(0)[0], 1.25)

    async def test_review_asks_for_zero_retention_and_a_closed_schema(self):
        ai.configure("sk-or-v1-test", 10)
        answer = {"choices": [{"message": {"content": '{"reply": "hi"}'}}],
                  "usage": {"cost": 0.001}}
        with mock.patch.object(ai, "_post", mock.AsyncMock(return_value=answer)) as post:
            found = await ai.review("prompt", {"type": "object", "properties": {
                "reply": {"type": "string"}}, "required": ["reply"]})
        self.assertEqual(found, {"reply": "hi"})
        sent = post.call_args.args[1]
        self.assertEqual(sent["provider"], {"zdr": True, "data_collection": "deny"})
        schema = sent["response_format"]["json_schema"]["schema"]
        self.assertIs(schema["additionalProperties"], False)

    async def test_chat_replays_tool_rounds(self):
        ai.configure("sk-or-v1-test", 10)
        raw = {"role": "assistant", "tool_calls": [
            {"id": "c1", "function": {"name": "get_rules", "arguments": "{}"}}]}
        with mock.patch.object(ai, "_post", mock.AsyncMock(
                return_value={"choices": [{"message": raw}]})) as post:
            reply = await ai.converse("system", [ai.said("hi", images=[("image/png", b"x")])],
                                      [{"name": "get_rules", "description": "",
                                        "parameters": {}}])
        self.assertEqual((reply.calls[0].name, reply.calls[0].id), ("get_rules", "c1"))
        sent = post.call_args.args[1]
        self.assertEqual(sent["messages"][1]["content"][1]["type"], "image_url")
        self.assertEqual(sent["provider"]["zdr"], True)
        self.assertNotIn("reasoning", sent)  # Claude answers without thinking as it is
        messages = ai._messages("s", [ai.answered(reply),
                                      ai.returned([{"id": "c1", "result": "{}"}])])
        self.assertIs(messages[1], raw)
        self.assertEqual(messages[2], {"role": "tool", "tool_call_id": "c1", "content": "{}"})
