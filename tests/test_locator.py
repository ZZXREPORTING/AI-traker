import unittest

from build import locate


class SourceTests(unittest.TestCase):
    def test_first_id(self):
        self.assertEqual(locate([[1, "收入12亿元"]], [1], "收入12亿元"), (1, "exact"))

    def test_fix_different_page(self):
        self.assertEqual(
            locate([[1, "收入12亿元"], [7, "订单12亿元"]], [1, 2], "订单12亿元"),
            (2, "relocated"),
        )

    def test_same_page_not_same_passage(self):
        self.assertEqual(
            locate([[1, "甲客户"], [1, "乙客户"]], [1], "乙客户"), (2, "relocated")
        )

    def test_ambiguous(self):
        self.assertEqual(
            locate([[1, "摘要"], [2, "订单"], [3, "订单"]], [1], "订单"),
            (None, "ambiguous"),
        )

    def test_fabricated_amount(self):
        self.assertEqual(
            locate([[2, "收入12亿元"]], [1], "收入21亿元"), (None, "missing")
        )

    def test_indices(self):
        for ids in [[], [0], [2], [-1], ["1"], [True]]:
            self.assertEqual(locate([[1, "原文"]], ids, "原文"), (None, "invalid"))

    def test_whitespace(self):
        self.assertEqual(locate([[1, "原文"]], [1], "   "), (None, "invalid"))


if __name__ == "__main__":
    unittest.main()
