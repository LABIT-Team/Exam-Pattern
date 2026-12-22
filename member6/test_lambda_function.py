import json
import unittest
from pathlib import Path

from analytics import summarize
from lambda_function import lambda_handler


class LambdaHandlerTests(unittest.TestCase):

    def setUp(self):
        path = Path(__file__).with_name("fixture.json")
        self.data = json.loads(path.read_text())

    def test_handler_result(self):
        result = lambda_handler(self.data, None)
        self.assertEqual(result, summarize(self.data))

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            lambda_handler([], None)

    def test_missing_data(self):
        with self.assertRaises(KeyError):
            lambda_handler({}, None)


if __name__ == "__main__":
    unittest.main()