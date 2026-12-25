import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace as Data

from init_agent import extract_metrics, display_metrics


class CostTests(unittest.TestCase):
    def report(self, **details):
        usage = Data(input_tokens=20000, output_tokens=2000, total_tokens=22000,
                     input_tokens_details=Data(**details),
                     output_tokens_details=Data(reasoning_tokens=1500))
        metrics, costs = extract_metrics(usage)
        with redirect_stdout(StringIO()) as output:
            display_metrics(metrics, costs, 0, 1, 1)
        return costs, output.getvalue()

    def test_example(self):
        costs, text = self.report(cached_tokens=12000, cache_write_tokens=3000)
        self.assertAlmostEqual(costs["total_cost"], 0.001995)
        self.assertIn("Total cost: $0.001995000", text)

    def test_missing_writes(self):
        costs, text = self.report(cached_tokens=12000)
        self.assertIsNone(costs["total_cost"])
        self.assertIn("Total cost: unavailable", text)
        self.assertIn("Output cost: $0.001000000", text)

    def test_small_write(self):
        _, text = self.report(cached_tokens=0, cache_write_tokens=1)
        self.assertIn("Cache write cost: $0.000000125", text)
