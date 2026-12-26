import json
import unittest
from collections import Counter

from benchmarks.__main__ import MAX_CALLS, MAX_TURNS, schedule
from benchmarks.cases import LEROBOT, R6, STUDY, SUITES


class FreshQuestions(unittest.TestCase):
    def test_coverage(self):
        self.assertEqual(SUITES["lerobot-r6"].cases, R6)
        self.assertEqual(Counter(c.group for c in R6), {"single": 4, "two-file": 4, "multi": 4})
        self.assertEqual(len({case.name for case in R6}), len(R6))
        self.assertEqual(len({case.prompt for case in R6}), len(R6))
        for case in R6:
            self.assertNotIn(case.name, {old.name for old in STUDY + LEROBOT})
            self.assertNotIn(case.prompt, {old.prompt for old in STUDY + LEROBOT})
            self.assertEqual(len(case.reads), len(set(case.reads)))
            self.assertEqual(len(case.reads), len(case.anchors))
            self.assertTrue(all(case.anchors))
            self.assertEqual(case.group, {1: "single", 2: "two-file"}.get(len(case.reads), "multi"))
            self.assertLessEqual(len(case.reads) + 1, MAX_CALLS)
            self.assertLessEqual(len(case.reads) + 2, MAX_TURNS)

    def test_grading(self):
        for case in R6:
            self.assertTrue(case.grade(json.dumps(case.expected)))
            for key in case.expected:
                wrong = dict(case.expected)
                wrong[key] = None
                self.assertFalse(case.grade(json.dumps(wrong)))
                del wrong[key]
                self.assertFalse(case.grade(json.dumps(wrong)))

    def test_balanced_pairs(self):
        plan = list(schedule(R6, 2, "adaptive", 42))
        self.assertEqual(len(plan), 48)
        first = Counter()
        for (rep, left, a), (peer, right, b) in zip(plan[::2], plan[1::2]):
            self.assertEqual((rep, left), (peer, right))
            self.assertEqual({a, b}, {"r6a", "r6b"})
            first[rep, left.group, a] += 1
        self.assertEqual(len(first), 12)
        self.assertEqual(set(first.values()), {2})
