import os
import tempfile
import unittest

from scanner import state as state_mod
from scanner.state import State


class StateTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, "state.json")

    def test_baseline_and_new_detection(self):
        st = State(self.path)
        self.assertFalse(st.is_seeded("nvd"))

        # Seed baseline with two ids.
        st.record("nvd", ["CVE-1", "CVE-2"], "2026-08-20T00:00:00+00:00")
        st.save()
        self.assertTrue(st.is_seeded("nvd"))
        self.assertFalse(st.is_new("nvd", "CVE-1"))
        self.assertTrue(st.is_new("nvd", "CVE-3"))

    def test_persists_across_instances(self):
        st = State(self.path)
        st.record("cisa_kev", ["CVE-9"], "2026-08-20T00:00:00+00:00")
        st.save()

        reloaded = State(self.path)
        self.assertFalse(reloaded.is_new("cisa_kev", "CVE-9"))
        self.assertEqual(reloaded.last_poll("cisa_kev"), "2026-08-20T00:00:00+00:00")

    def test_dedupe_preserves_order_and_caps(self):
        orig_cap = state_mod.MAX_SEEN_PER_SOURCE
        state_mod.MAX_SEEN_PER_SOURCE = 3
        try:
            st = State(self.path)
            st.record("nvd", ["a", "b"], "t1")
            st.record("nvd", ["b", "c", "d"], "t2")  # b is a dup
            self.assertEqual(st._bucket("nvd")["seen"], ["b", "c", "d"])  # capped to last 3
        finally:
            state_mod.MAX_SEEN_PER_SOURCE = orig_cap

    def test_corrupt_state_treated_as_empty(self):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write("{ this is not valid json")
        st = State(self.path)  # must not raise
        self.assertFalse(st.is_seeded("nvd"))

    def test_atomic_save_leaves_no_temp_files(self):
        st = State(self.path)
        st.record("nvd", ["x"], "t")
        st.save()
        leftovers = [f for f in os.listdir(self.dir) if f.startswith(".state-")]
        self.assertEqual(leftovers, [])


if __name__ == "__main__":
    unittest.main()
