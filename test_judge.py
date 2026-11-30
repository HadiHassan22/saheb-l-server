import unittest

import judge
import rules
import settings

S = {name: spec["default"] for name, spec in settings.SETTINGS.items()}


def answers(severity=0.0, steering=0.0, self_harm=0.0, **scores):
    found = {name: {"noul": scores.get(name, 0.0)} for name in judge.HAZARDS}
    found.update(steering={"noul": steering}, self_harm={"noul": self_harm},
                 severity={"score": severity})
    return found


class Routing(unittest.TestCase):
    def test_low_scores_clear(self):
        self.assertEqual(judge.route(judge.screen(answers(harassment=0.1)), S), judge.CLEAR)

    def test_unsure_goes_to_review(self):
        self.assertEqual(judge.route(judge.screen(answers(harassment=0.5)), S), judge.REVIEW)

    def test_sure_is_reported(self):
        self.assertEqual(judge.route(judge.screen(answers(hate=0.9)), S), judge.REPORT)

    def test_talking_to_the_moderator_is_always_reviewed(self):
        screening = judge.screen(answers(harassment=0.1, steering=0.8))
        self.assertEqual(judge.route(screening, S), judge.REVIEW)

    def test_missing_answers_count_as_zero(self):
        screening = judge.screen({})
        self.assertEqual(screening.top_score, 0.0)
        self.assertEqual(judge.route(screening, S), judge.CLEAR)


class Verdicts(unittest.TestCase):
    def test_words_alone_are_never_severe(self):
        found = judge.first_check_verdict(judge.screen(answers(harassment=0.95, severity=3.0)))
        self.assertEqual((found.rule, found.severity), (1, judge.SERIOUS))

    def test_a_threat_can_be_severe(self):
        found = judge.first_check_verdict(judge.screen(answers(threat=0.95, severity=2.8)))
        self.assertEqual((found.rule, found.severity), (3, judge.SEVERE))
        self.assertIn(rules.title(3), found.explanation)

    def test_review_without_a_violation_reports_nothing(self):
        self.assertIsNone(judge.verdict({"violation": False, "rule": 0, "severity": "none",
                                         "explanation": ""}))

    def test_a_malformed_review_reports_nothing(self):
        for bad in ({"violation": True, "rule": 99, "severity": "mild", "explanation": "x"},
                    {"violation": True, "rule": 1, "severity": "huge", "explanation": "x"},
                    {"violation": True, "rule": 1, "severity": "mild", "explanation": ""}):
            self.assertIsNone(judge.verdict(bad))

    def test_review_severity_is_capped_by_rule(self):
        found = judge.verdict({"violation": True, "rule": 2, "severity": "severe",
                               "explanation": "A slur aimed at a member."})
        self.assertEqual(found.severity, judge.SERIOUS)

    def test_every_hazard_names_a_rule(self):
        for rule, *_ in judge.HAZARDS.values():
            self.assertTrue(1 <= rule <= len(rules.RULES))

    def test_the_review_prompt_lists_every_rule(self):
        prompt = judge.review_prompt("state")
        for line in rules.numbered():
            self.assertIn(line, prompt)


class SectarianTalk(unittest.TestCase):
    def test_only_clear_inflammatory_talk_goes_on(self):
        go = judge.sectarian({"topic": {"noul": 0.9}, "severity": {"score": 2.4}})
        mild = judge.sectarian({"topic": {"noul": 0.9}, "severity": {"score": 1.0}})
        unsure = judge.sectarian({"topic": {"noul": 0.5}, "severity": {"score": 3.0}})
        self.assertTrue(judge.escalates(go, S))
        self.assertFalse(judge.escalates(mild, S))
        self.assertFalse(judge.escalates(unsure, S))


class Settings(unittest.TestCase):
    def test_defaults_are_in_range(self):
        for name, spec in settings.SETTINGS.items():
            self.assertIsNone(settings.check(name, spec["default"]))

    def test_out_of_range_is_refused(self):
        self.assertIsNotNone(settings.check("report_percent", 10))
        self.assertIsNotNone(settings.check("nope", 10))
