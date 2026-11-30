"""The server's rules of conduct. The checks in judge.py judge a flagged
message against these, and refer to them by number, so the order matters:
rules 3 to 6 are the only ones a violation of which can be severe.
"""

RULES = [
    ("No harassment",
     "Don't insult, demean or pile on another member. Teasing between "
     "friends is fine; if someone asks you to stop, stop."),
    ("No hate",
     "No slurs or attacks on anyone's religion, sect, ethnicity, nationality, "
     "gender or sexuality. Arguing about politics and religion is allowed; "
     "attacking people for who they are is not."),
    ("No threats",
     "No threats of violence or harm, including veiled ones."),
    ("No doxxing",
     "Never post someone's private information: phone number, address, "
     "workplace, photos, or real identity without their consent."),
    ("No sexual content",
     "Nothing sexually explicit, and never anything sexual involving minors."),
    ("No spam or scams",
     "No flooding, mass mentions, unsolicited ads or phishing links."),
    ("Swearing is allowed",
     "Swearing on its own is fine. Aiming it at someone to hurt them is not."),
    ("Follow Discord's rules",
     "Discord's Terms of Service and Community Guidelines apply here too."),
]


def title(n):
    return RULES[n - 1][0] if 1 <= n <= len(RULES) else f"Rule {n}"


def numbered():
    """The rules as lines: "1. Title: body"."""
    return [f"{n}. {name}: {body}" for n, (name, body) in enumerate(RULES, 1)]
