#!/usr/bin/env python3

# Tests for guitarflash

import unittest

import guitarflash


class GuitarflashTests(unittest.TestCase):

    def test_guitarflash(self):
        chart = guitarflash.fret_notation_to_diagram('xooaba')
        print(chart)
        self.assertEqual(chart, '''  x _ _ _ _ _
  | | | | | |
  | | | | | |
- | | | | | |
  | | | | | |
- | | | | | |
  | | | | | |
- | | | | | |
  | | | | | |
- | | | | | |
  | | | █ | █
  | | | | █ |
= | | | | | |
''')
