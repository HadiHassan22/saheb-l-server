"""The numbers moderation runs by. An admin changes one by asking the bot;
the range each can take is fixed here, so no setting can switch the checks
off or make every message a report.
"""

import store

SETTINGS = {
    # The two strictness dials. Every flagged message gets a fast first
    # check. At or above `report_percent` it is reported to the admins on
    # that check alone; between the two, a second model reviews it first;
    # below `review_percent` it is cleared. Lower is stricter for both.
    "report_percent": {
        "default": 80, "min": 50, "max": 99,
        "label": "How sure the first check must be to report on its own",
        "describe": "{}%",
    },
    "review_percent": {
        "default": 30, "min": 10, "max": 90,
        "label": "How likely a flagged message must look to get a second look",
        "describe": "{}%",
    },
    # Talk flagged with a sectarian watch word must be this certainly
    # sectarian, political or religious, and at least inflammatory, before
    # it is checked any further (judge.escalates).
    "sectarian_percent": {
        "default": 80, "min": 50, "max": 99,
        "label": "How sure the sectarian talk check must be to pass a message on",
        "describe": "{}%",
    },
}


def current():
    """Every setting's value: whatever an admin set it to, else its default."""
    saved = store.load("settings", {})
    return {name: saved.get(name, spec["default"]) for name, spec in SETTINGS.items()}


def check(name, value):
    """None if `value` is allowed for setting `name`, else why not."""
    spec = SETTINGS.get(name)
    if spec is None:
        return f"there is no setting called {name}"
    if not spec["min"] <= value <= spec["max"]:
        return f"{spec['label']} must be between {spec['min']} and {spec['max']}"
    return None


def apply(name, value):
    problem = check(name, value)
    if problem:
        raise ValueError(problem)
    saved = store.load("settings", {})
    saved[name] = value
    store.save("settings", saved)


def describe(name, value):
    return SETTINGS[name]["describe"].format(value)
