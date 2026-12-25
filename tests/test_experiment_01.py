import unittest

from analysis.experiment_01 import analyze, cost_components, hidden_on_arrival, intervals


def attempt(case, strategy, cost, success, status="completed", repetition=1):
    return dict(case=case, repetition=repetition, strategy=strategy, group="single",
                model="example", status=status, success=success, total_cost=cost,
                tool_calls=[], masked_requests=int(strategy == "mask-2"))


class ExperimentTests(unittest.TestCase):
    def test_first_exposure_only_counts_batches_with_a_next_request(self):
        calls = [dict(turn_number=t, status="executed", tool_name="read_file", observation_bytes=50)
                 for t in (1, 1, 1, 1, 2, 2, 2)]
        rows = [dict(strategy=arm, turns=2, status="turn_limit", tool_calls=calls)
                for arm in ("baseline", "mask-2")]
        stats = hidden_on_arrival(rows, 2)
        self.assertEqual(stats["outputs"], 2)
        self.assertEqual(stats["bytes"], 100)
        self.assertEqual(stats["affected_hitting_limits"], 1)

    def test_rate_decomposition_reconstructs_charged_amount(self):
        rates = {"ordinary input": .10, "cached input": .01, "cache writes": .125, "output": .50}
        totals = dict(input_tokens=20000, cached_tokens=12000, cache_write_tokens=3000,
                      output_tokens=2000, total_cost=.001995)
        parts = cost_components(totals, rates)
        self.assertAlmostEqual(sum(parts.values()), totals["total_cost"])
        self.assertLess(parts["read_discount"], 0)
        self.assertGreater(parts["write_premium"], 0)
        totals["cache_write_tokens"] = None
        self.assertIsNone(cost_components(totals, rates))

    def test_partial_pairs_exclude_api_failure_but_count_limit(self):
        rows = [
            attempt("A", "mask-2", 3, None, "tool_limit"),
            attempt("A", "baseline", 2, 1),
            attempt("B", "baseline", 10, 1),
            attempt("B", "mask-2", None, None, "api_error"),
            attempt("C", "baseline", 1, 1),
        ]
        data = analyze(rows, 12)
        self.assertEqual(data["matched_pairs"], 1)
        self.assertEqual(data["unmatched_attempts"], 3)
        self.assertNotIn("bootstrap_95", data)
        self.assertEqual(data["matched_totals"]["mask-2"]["solved_per_attempt"], 0)
        self.assertEqual(data["comparison"]["total_cost"]["reduction_fraction"], -0.5)
        self.assertEqual(data["changed_answers"][0]["winner"], "baseline")

    def test_repetitions_stay_together(self):
        pairs = []
        for case in ("A", "B", "C"):
            for rep in (1, 2):
                pairs.append((attempt(case, "baseline", 4, rep % 2, repetition=rep),
                              attempt(case, "mask-2", rep * 2, 1 - rep % 2, repetition=rep)))
        stats = intervals(pairs, draws=100)
        self.assertEqual(stats["cost_reduction"], [0.25, 0.25])
        self.assertEqual(stats["solve_rate_delta"], [0.0, 0.0])
        pairs[0][0]["total_cost"] = None
        self.assertIsNone(intervals(pairs, draws=100)["cost_reduction"])

    def test_do_not_issue_conclusion_for_unmatched_attempt(self):
        data = analyze([attempt("A", "baseline", 1, 1)], 2)
        self.assertEqual(data["matched_pairs"], 0)
        self.assertNotIn("comparison", data)
