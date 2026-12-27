from collections import Counter
import json
from pathlib import Path
import unittest

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def read(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FixtureTests(unittest.TestCase):
    def test_evaluation_size_and_category_distribution(self):
        dataset = read("ground_truth.json")
        questions = dataset["questions"]
        self.assertEqual(len(questions), 30)
        self.assertEqual(Counter(q["category"] for q in questions), {
            "straightforward": 12, "ambiguous": 6, "multi_topic": 5,
            "out_of_syllabus": 4, "poorly_formatted": 3,
        })
        self.assertTrue(dataset["is_mock"])

    def test_unique_ids_and_valid_labels(self):
        topics = {t["topic_id"] for t in read("syllabus.json")["topics"]}
        questions = read("ground_truth.json")["questions"]
        self.assertEqual(len({q["id"] for q in questions}), len(questions))
        for question in questions:
            self.assertIn(question["expected_topic_id"], topics | {None})
            self.assertTrue(question["label_rationale"])
            self.assertTrue(question["is_mock"])

    def test_development_data_is_separate(self):
        dev = read("prompt_dev_examples.json")["questions"]
        evaluation = read("ground_truth.json")["questions"]
        self.assertTrue({q["id"] for q in dev}.isdisjoint(q["id"] for q in evaluation))
        self.assertTrue({q["prompt"] for q in dev}.isdisjoint(q["prompt"] for q in evaluation))


if __name__ == "__main__":
    unittest.main()
