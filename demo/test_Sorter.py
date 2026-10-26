"""Unit tests for demo/sorter.py — sort_numbers()."""

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

import unittest
from sorter import sort_numbers


class TestSortNumbers(unittest.TestCase):

    def test_sorted_order(self):
        self.assertEqual(sort_numbers([3, 1, 2]), [1, 2, 3])

    def test_already_sorted(self):
        self.assertEqual(sort_numbers([1, 2, 3]), [1, 2, 3])

    def test_reverse_order(self):
        self.assertEqual(sort_numbers([5, 4, 3, 2, 1]), [1, 2, 3, 4, 5])

    def test_empty_list(self):
        self.assertEqual(sort_numbers([]), [])

    def test_single_element(self):
        self.assertEqual(sort_numbers([7]), [7])

    def test_does_not_mutate_input(self):
        original = [3, 1, 2]
        sort_numbers(original)
        self.assertEqual(original, [3, 1, 2])

    def test_duplicates(self):
        self.assertEqual(sort_numbers([2, 2, 1]), [1, 2, 2])

    def test_negative_numbers(self):
        self.assertEqual(sort_numbers([3, -1, -5, 0]), [-5, -1, 0, 3])


if __name__ == "__main__":
    unittest.main()
