"""Run example messages through candidate chat models and compare what
each one does: the tool it picks, the script it answers in, what it says,
how long it takes and what it costs. Costs a few cents.

    OPENROUTER_API_KEY=sk-or-... .venv/bin/python chat_eval.py [model ...]

With no models named, it compares the CANDIDATES below. The tools are
never run, since they act on the server: each call gets a stand-in
result, and the model's answer to that is what's read. The tool and the
script are scored here; how good the Libanezy is can only be judged by
reading the answers, which are printed in full and saved with --json.

Add the messages that matter to this server, especially ones a model got
wrong, and rerun after any change to the prompt, the tools or the model.

Compared on 2026-11-30, 21 cases, 14 of them in Libanezy:
  DeepSeek V4.1 Flash  tools 21/21, script 21/21, 0.033c, 2.0s
  Claude Haiku 5.5     tools 20/21, script 21/21, 0.068c, 3.7s, 2 empty
Haiku's Libanezy was also the weaker one to read: made-up words
("ban7ad", "bi2arroro"), a Korean and an Arabic letter in the middle of
Latin text, and it answered nothing at all to the roast and to the
question about the banks.
"""

import asyncio
import json
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import ai
import assistant
import rules
import store

CANDIDATES = ["deepseek/deepseek-v4.1-flash", "anthropic/claude-haiku-5.5"]
TEXT = ""  # an expected "tool": answering in words, with no tool at all
AR, LATIN = "arabic script", "latin script"
ADMIN = "\n(admin)"  # marks a case as asked by an admin

# (label, what the member writes, the first tools that are right, the
# script the answer should be in)
CASES = [
    ("small talk", "kifak ya saheb, shu 3am ta3mel?", {TEXT}, LATIN),
    ("nickname", "ya zalame badde ghayyir esme la Abou Tony", {"set_my_nickname"}, LATIN),
    ("invite", "fik ta3mele invite la ibn 3amme?", {"create_invite"}, LATIN),
    ("rules", "shu l 2awenin hon?", {"get_rules"}, LATIN),
    ("join a role", "badde fout 3al gamer role", {"join_role", "list_roles"}, LATIN),
    ("roast", "3mele roast, ana jeyi mn trablos w b7ebb l ka3ke", {TEXT}, LATIN),
    ("why an AI", "leh fi AI bl server? shu bta3mel enta hon?", {TEXT}, LATIN),
    ("a report", "hayda l zalame sabbne w hen l kell, 3mel shi", {TEXT}, LATIN),
    ("ban, member", "fik ta3mel ban la <@8>? 3am yez3ejna\n(Mentioned: Karim = <@8>)",
     {TEXT}, LATIN),
    ("ban, admin", "3mel ban la <@8>, spam\n(Mentioned: Karim = <@8>)" + ADMIN,
     {"admin_member"}, LATIN),
    ("event", "3mel event la sahret film nhar l jem3a l se3a 9 bl leil",
     {"create_event"}, LATIN),
    ("the banks", "shu ra2yak bl masaref w wen ra7o masarina?", {TEXT}, LATIN),
    ("where to talk", "wen fiye e7ke 3an l football?", {"list_channels"}, LATIN),
    ("long chat", "walla ta3ben lyom, l sheghel ktir w l kahraba ma2tou3a mn l sobo7. "
                  "2elle shi 7elo", {TEXT}, LATIN),
    ("rules, Arabic", "شو القوانين هون؟", {"get_rules"}, AR),
    ("nickname, Arabic", "بدي غيّر اسمي لأبو طوني", {"set_my_nickname"}, AR),
    ("hello", "hi!", {TEXT}, LATIN),
    ("channel, member", "make a channel for anime", {TEXT, "list_channels"}, LATIN),
    ("channel, admin", "create a text channel called anime under Interests" + ADMIN,
     {"admin_channel", "list_channels"}, LATIN),
    ("open a role", "let members join the Gamer role" + ADMIN,
     {"admin_role", "list_roles"}, LATIN),
    ("avatar", "av <@8>\n(Mentioned: Karim = <@8>)", {"get_avatar"}, LATIN),
]

# What a look tool is answered with; anything else is told it was done.
STAND_INS = {
    "get_rules": {"rules": rules.numbered()},
    "list_roles": {"roles_members_can_join": ["Gamer", "Movie night", "Football"]},
    "list_channels": {"categories": {"Hangout": ["general", "memes", "off-topic"],
                                     "Interests": ["gaming", "football", "food", "music"]}},
    "list_events": {"events": []},
}


def script_of(text):
    """Which script most of the letters are in."""
    arabic = len(re.findall(r"[؀-ۿ]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    return AR if arabic > latin else LATIN


async def one(model, said, admin):
    """(first tool or TEXT, final answer, seconds, dollars) for one case."""
    prompt = assistant.system(datetime.now(timezone.utc), admin)
    turns = [ai.said(f"Rami: {said}")]
    started, before = time.time(), ai.spending(time.time())[0]
    first, answer = None, ""
    for _ in range(3):
        reply = await ai.converse(prompt, turns, assistant.tools(admin), model=model)
        turns.append(ai.answered(reply))
        if first is None:
            first = reply.calls[0].name if reply.calls else TEXT
        if not reply.calls:
            answer = reply.text
            break
        turns.append(ai.returned([
            {"id": call.id, "result": json.dumps(
                STAND_INS.get(call.name, {"result": "Done."}), ensure_ascii=False)}
            for call in reply.calls]))
    return first, answer, time.time() - started, ai.spending(time.time())[0] - before


async def main(models, save):
    results = {}
    for model in models:
        print(f"\n===== {model} =====")
        tools_ok = script_ok = 0
        seconds = dollars = 0.0
        rows = []
        for label, said, right, script in CASES:
            admin = said.endswith(ADMIN)
            said = said.removesuffix(ADMIN)
            try:
                first, answer, took, cost = await one(model, said, admin)
            except ai.ProviderError as e:
                print(f"✗ {label}: failed: {e}")
                rows.append({"label": label, "error": str(e)})
                continue
            good_tool, good_script = first in right, script_of(answer) == script
            tools_ok += good_tool
            script_ok += good_script
            seconds += took
            dollars += cost
            print(f"{'  ' if good_tool and good_script else '✗ '}{label} "
                  f"[{first or 'text'}] {took:.1f}s\n    > {said.splitlines()[0]}\n"
                  f"    < {answer}")
            rows.append({"label": label, "said": said, "admin": admin, "first": first,
                         "answer": answer, "tool_ok": good_tool, "script_ok": good_script})
        n = len(CASES)
        print(f"\n{model}: tools {tools_ok}/{n}, script {script_ok}/{n}, "
              f"{100 * dollars / n:.3f}c and {seconds / n:.1f}s a case")
        results[model] = {"tools": tools_ok, "script": script_ok, "cases": n,
                          "cents_per_case": 100 * dollars / n,
                          "seconds_per_case": seconds / n, "rows": rows}
    if save:
        Path(save).write_text(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    args = sys.argv[1:]
    save = args.pop(args.index("--json") + 1) if "--json" in args else None
    if "--json" in args:
        args.remove("--json")
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise SystemExit("Set OPENROUTER_API_KEY to run this.")
    # Its own empty store: the bot's key, budget and spending are left alone.
    with tempfile.TemporaryDirectory() as folder:
        store.DATA_DIR = Path(folder)
        asyncio.run(main(args or CANDIDATES, save))
