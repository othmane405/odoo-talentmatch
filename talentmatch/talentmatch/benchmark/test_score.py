import unittest

from benchmark.score import evaluate


class BenchmarkScoringTests(unittest.TestCase):
    def setUp(self):
        self.dataset = {
            "dataset": "unit-test",
            "cases": [
                {"case_id": "A", "text": "Used Python.", "gold_status": "demonstrated"},
                {"case_id": "B", "text": "Knows SQL.", "gold_status": "mention_only"},
                {"case_id": "C", "text": "No evidence.", "gold_status": "not_found"},
            ],
        }
        self.predictions = [
            {"case_id": "A", "predicted_status": "demonstrated", "evidence": "Used Python."},
            {"case_id": "B", "predicted_status": "demonstrated", "evidence": "Knows SQL."},
            {"case_id": "C", "predicted_status": "not_found", "evidence": ""},
        ]

    def test_metrics_and_exact_citations(self):
        report = evaluate(self.dataset, self.predictions)
        self.assertEqual(report["evaluated_cases"], 3)
        self.assertAlmostEqual(report["accuracy"], 2 / 3, places=4)
        self.assertEqual(report["exact_citation_rate"], 1.0)
        self.assertEqual(report["confusion_matrix"]["mention_only"]["demonstrated"], 1)

    def test_invalid_supplied_quote_is_counted(self):
        predictions = list(self.predictions)
        predictions[1] = dict(predictions[1], evidence="Invented quotation.")
        report = evaluate(self.dataset, predictions)
        self.assertEqual(report["exact_citation_rate"], 0.5)
        self.assertEqual(report["invalid_citations"], 1)

    def test_missing_prediction_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Missing predictions"):
            evaluate(self.dataset, self.predictions[:2])

    def test_unknown_label_is_rejected(self):
        predictions = list(self.predictions)
        predictions[0] = dict(predictions[0], predicted_status="maybe")
        with self.assertRaisesRegex(ValueError, "Invalid predicted_status"):
            evaluate(self.dataset, predictions)


if __name__ == "__main__":
    unittest.main()
