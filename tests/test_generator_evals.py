import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from conciliacion import evals
from conciliacion.cli import main
from conciliacion.generator import generate, load_dataset, write_dataset
from conciliacion.rut import is_valid_rut
from tests.helpers import CFG

ROOT = Path(__file__).resolve().parent.parent


class TestGenerator(unittest.TestCase):
    def test_same_seed_same_data_different_seed_different_data(self):
        self.assertEqual(generate(4, 80), generate(4, 80))
        self.assertNotEqual(generate(4, 80)[1], generate(5, 80)[1])

    def test_ground_truth_covers_every_bank_row_and_every_folio_exists(self):
        invs, txs, truth = generate(6, 120)
        self.assertEqual([t.id for t in txs], [t["tx"] for t in truth])
        folios = {i.folio for i in invs}
        for t in truth:
            self.assertTrue(set(t["folios"]) <= folios)

    def test_master_data_is_well_formed(self):
        invs, txs, _ = generate(6, 120)
        self.assertEqual(len({i.folio for i in invs}), len(invs))
        for i in invs:
            self.assertTrue(is_valid_rut(i.rut))
            self.assertEqual(i.total, i.net + i.iva)
            if i.kind != "nota_credito":
                self.assertAlmostEqual(i.iva, i.net * 0.19, delta=1)
            else:
                self.assertLess(i.total, 0)
        self.assertTrue(all(isinstance(t.amount, int) for t in txs))

    def test_committed_datasets_are_exactly_what_the_generator_produces(self):
        for split, seed in (("dev", 11), ("heldout", 2027)):
            with tempfile.TemporaryDirectory() as d:
                write_dataset(seed, d)
                for name in ("invoices.csv", "bank.csv", "truth.json"):
                    self.assertEqual((Path(d) / name).read_text(encoding="utf-8"),
                                     (ROOT / "data" / split / name).read_text(encoding="utf-8"), f"{split}/{name}")

    def test_every_scenario_kind_is_present_in_dev(self):
        kinds = {t["kind"] for t in load_dataset(str(ROOT / "data" / "dev"))[2]}
        self.assertTrue({"exact_id", "grouped", "nc_grouped", "partial", "duplicate", "anulada_paid", "wrong_folio",
                         "ambiguous_twin", "bank_fee", "unknown_deposit", "tolerance", "short_pay"} <= kinds)


class TestEvals(unittest.TestCase):
    def setUp(self):
        self.invs, self.txs, self.truth = load_dataset(str(ROOT / "data" / "dev"))

    def test_dev_gate_passes(self):
        m = evals.evaluate(self.invs, self.txs, self.truth, CFG)
        self.assertEqual(evals.gate(m), [], m["wrong_auto_detail"])

    def test_no_escalate_kind_is_ever_auto_posted(self):
        self.assertEqual(evals.evaluate(self.invs, self.txs, self.truth, CFG)["escalate_kinds_auto_posted"], 0)

    def test_baseline_posts_wrong_entries_that_the_policy_does_not(self):
        rules = evals.evaluate(self.invs, self.txs, self.truth, CFG)
        base = evals.evaluate(self.invs, self.txs, self.truth, CFG, baseline=True)
        self.assertEqual(rules["wrong_auto"], 0)
        self.assertGreater(base["wrong_auto"], 10)
        self.assertGreater(rules["link_recall"], base["link_recall"])

    def test_metrics_are_internally_consistent(self):
        m = evals.evaluate(self.invs, self.txs, self.truth, CFG)
        self.assertEqual(sum(v["n"] for v in m["by_kind"].values()), m["n_bank_rows"])
        self.assertEqual(sum(v["auto"] for v in m["by_kind"].values()), m["auto_posted"])
        self.assertLessEqual(m["pending_truth_in_top3"], m["pending_with_link_truth"])

    def test_sweep_is_monotone_in_auto_rate(self):
        rows = evals.sweep(self.invs, self.txs, self.truth, CFG)
        rates = [r["auto_rate"] for r in rows]
        self.assertEqual(rates, sorted(rates, reverse=True))

    def test_heldout_refuses_to_run_twice(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "heldout.json"
            with mock.patch.object(evals, "HELDOUT_RESULT", fake):
                fake.write_text("{}", encoding="utf-8")
                self.assertEqual(main(["eval", "--split", "heldout"]), 2)
                self.assertEqual(fake.read_text(encoding="utf-8"), "{}")

    def test_config_fails_closed(self):
        from conciliacion.config import load_config
        with tempfile.TemporaryDirectory() as d:
            for bad in ({"auto_threshold": 0}, {"auto_limit": -1}, {"nope": 1}, {"tol_abs": 1, "rounding_max": 9},
                        {"subset_max": 99}):
                p = Path(d) / "c.json"
                p.write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(ValueError):
                    load_config(str(p))
        self.assertEqual(load_config(str(ROOT / "config" / "policy.json")).auto_limit, 5_000_000)


class TestCli(unittest.TestCase):
    def test_end_to_end_run_review_panel_audit(self):
        with tempfile.TemporaryDirectory() as d:
            db, panel = os.path.join(d, "r.db"), os.path.join(d, "p.html")
            self.assertEqual(main(["run", "--data", str(ROOT / "data" / "dev"), "--db", db]), 0)
            self.assertEqual(main(["review", "reject", "P-T0003", "--db", db, "--actor", "ana", "--note", "cheque sin dueno"]), 0)
            self.assertEqual(main(["review", "reject", "P-T0003", "--db", db, "--actor", "ana", "--note", "x"]), 2)
            for bad in ("foo", "1001", "1001:x", "1:2:3"):
                self.assertEqual(main(["review", "reassign", "P-T0007", "--db", db, "--actor", "ana", "--note", "x", "--lines", bad]), 2, bad)
            self.assertEqual(main(["panel", "--db", db, "--out", panel]), 0)
            self.assertEqual(main(["audit", "--db", db]), 0)
            self.assertIn("Cola de excepciones", Path(panel).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
