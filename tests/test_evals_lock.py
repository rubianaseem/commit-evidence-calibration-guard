import json
import unittest

from evals.harness import heldout_hash_ok, run_all


class Lock(unittest.TestCase):
    def test_heldout_hash_matches(self):
        ok, got = heldout_hash_ok()
        self.assertTrue(ok, got)

    def test_eval_is_deterministic_and_has_no_nan(self):
        a, b = run_all(), run_all()
        self.assertEqual(json.dumps(a, sort_keys=True, default=str), json.dumps(b, sort_keys=True, default=str))
        self.assertEqual(a["heldout"]["systems"]["full"]["unsupported_claims"].split("/")[0], "0")

    def test_gold_has_no_overlap_between_dev_and_heldout_templates(self):
        from evals.build_gold_v2 import POOL
        for key, pools in POOL.items():
            self.assertFalse(set(pools["A"]) & set(pools["B"]), key)


if __name__ == "__main__":
    unittest.main()
