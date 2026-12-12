"""messages.py: collect notes per cabinet (S4, W1g)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import messages  # noqa: E402


class TestMessages(unittest.TestCase):
    def test_per_rebuild_fresh_without_prefix_without_double(self):
        messages.begin("K1")
        messages.report("[Innenausbau] SK 1: Kasten gekürzt\n")
        messages.report("[Innenausbau] SK 1: Kasten gekürzt\n")
        messages.end()
        messages.report("ohne Korpus")            # not in a list
        self.assertEqual(messages.for_("K1"), ["SK 1: Kasten gekürzt"])
        messages.begin("K1")                     # rebuild: empty
        messages.end()
        self.assertEqual(messages.for_("K1"), [])


if __name__ == "__main__":
    unittest.main()
