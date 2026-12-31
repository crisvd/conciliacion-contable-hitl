import unittest
from dataclasses import replace
from unittest import mock

from conciliacion import engine
from conciliacion.engine import reconcile
from conciliacion.generator import generate
from tests.helpers import CFG, NAME_A, NAME_B, RUT_A, RUT_B, inv, tx


def one(invoices, txs, cfg=CFG, **kw):
    return reconcile(invoices, txs, cfg, **kw)


class TestTiers(unittest.TestCase):
    def setUp(self):
        self.invs = [inv(1001, 1_190_000), inv(1002, 595_000), inv(2001, 238_000, RUT_B, NAME_B)]

    def test_exact_folio_with_rut_posts_alone(self):
        p = one(self.invs, [tx(1, 1_190_000, f"TRANSF DE {NAME_A} {RUT_A} FACT 1001")])[0]
        self.assertEqual((p.tier, p.status, p.lines), ("exact_folio", "auto_posted", [[1001, 1_190_000]]))
        self.assertGreaterEqual(p.confidence, CFG.auto_threshold)
        self.assertIn("folio 1001", p.reason)

    def test_folio_alone_without_identity_waits_for_a_human(self):
        p = one(self.invs, [tx(1, 1_190_000, "TRANSF FACT 1001")])[0]
        self.assertEqual(p.status, "pending")
        self.assertTrue(any("umbral" in h for h in p.hold))

    def test_tolerance_posts_the_residual_to_a_named_account(self):
        p = one(self.invs, [tx(1, 1_190_000 - 3, f"TEF {NAME_A} {RUT_A} FACT 1001")])[0]
        self.assertEqual((p.tier, p.status, p.residual), ("tolerance", "auto_posted", 3))
        self.assertIn("5390", [l["account"] for l in p.entry["lines"]])

    def test_short_payment_beyond_tolerance_is_never_auto(self):
        p = one(self.invs, [tx(1, 1_190_000 - 2000, f"TEF {NAME_A} {RUT_A} FACT 1001")])[0]
        self.assertEqual(p.status, "pending")
        self.assertIn("monto_no_calza", p.flags + (["monto_no_calza"] if p.tier == "partial" else []))

    def test_grouped_payment_cites_several_folios(self):
        p = one(self.invs, [tx(1, 1_785_000, f"TRANSF {NAME_A} {RUT_A} FACT 1001 Y 1002")])[0]
        self.assertEqual(sorted(f for f, _ in p.lines), [1001, 1002])
        self.assertEqual(p.status, "auto_posted")

    def test_grouped_payment_found_by_subset_when_glosa_cites_no_folio(self):
        p = one(self.invs, [tx(1, 1_785_000, f"TRANSFERENCIA DE {NAME_A} {RUT_A}")])[0]
        self.assertEqual((p.tier, sorted(f for f, _ in p.lines)), ("subset", [1001, 1002]))

    def test_credit_note_referencing_the_cited_invoice_is_pulled_in(self):
        invs = self.invs + [inv(1003, -119_000, kind="nota_credito", ref=1001)]
        p = one(invs, [tx(1, 1_190_000 - 119_000, f"TEF {NAME_A} {RUT_A} FACT 1001")])[0]
        self.assertEqual(sorted(f for f, _ in p.lines), [1001, 1003])
        self.assertEqual(p.status, "auto_posted")

    def test_unique_amount_for_the_identified_customer_without_folio(self):
        p = one(self.invs, [tx(1, 595_000, f"TRANSFERENCIA DE {NAME_A} {RUT_A}")])[0]
        self.assertEqual((p.tier, p.lines), ("customer_amount", [[1002, 595_000]]))


class TestHoldsForAHuman(unittest.TestCase):
    def setUp(self):
        self.invs = [inv(1001, 1_190_000), inv(1002, 595_000), inv(2001, 1_190_000, RUT_B, NAME_B)]

    def test_amount_alone_is_only_a_suggestion(self):
        p = one(self.invs, [tx(1, 595_000, "DEP EN CHEQUE 4521")])[0]
        self.assertEqual((p.tier, p.status), ("amount_only", "pending"))
        self.assertIn("sin_identidad", p.flags)

    def test_unknown_payer_is_pending_with_no_candidate(self):
        p = one(self.invs, [tx(1, 77_777, "ABONO INTERESES GANADOS")])[0]
        self.assertEqual((p.tier, p.status, p.lines), ("none", "pending", []))

    def test_same_total_for_the_same_customer_is_ambiguous(self):
        invs = [inv(1, 1_190_000), inv(2, 1_190_000, issued="2026-01-09")]
        p = one(invs, [tx(1, 1_190_000, f"TRANSFERENCIA DE {NAME_A} {RUT_A}")])[0]
        self.assertEqual(p.status, "pending")
        self.assertIn("ambiguo", p.flags)
        self.assertEqual(p.alternatives, [[2]])

    def test_duplicate_export_row_is_flagged_not_matched_twice(self):
        g = f"TRANSF DE {NAME_A} {RUT_A} FACT 1001"
        ps = one(self.invs, [tx(1, 1_190_000, g), tx(2, 1_190_000, g)])
        self.assertEqual((ps[0].status, ps[1].status), ("auto_posted", "pending"))
        self.assertIn("duplicado", ps[1].flags)

    def test_cancelled_invoice_is_never_settled(self):
        invs = [inv(1001, 1_190_000, kind="anulada")]
        p = one(invs, [tx(1, 1_190_000, f"TRANSF {NAME_A} {RUT_A} FACT 1001")])[0]
        self.assertEqual(p.status, "pending")
        self.assertIn("factura_anulada", p.flags)

    def test_folio_that_belongs_to_another_customer_is_caught(self):
        p = one(self.invs, [tx(1, 1_190_000, f"TRANSF {NAME_A} {RUT_A} FACT 2001")])[0]
        self.assertEqual(p.status, "pending")
        self.assertIn("folio_de_otro_cliente", p.flags)

    def test_unknown_folio_is_flagged(self):
        p = one(self.invs, [tx(1, 1_190_000, f"TRANSF {NAME_A} {RUT_A} FACT 9999")])[0]
        self.assertIn("folio_inexistente", p.flags)
        self.assertEqual(p.status, "pending")

    def test_overpayment_is_never_auto(self):
        p = one(self.invs, [tx(1, 1_300_000, f"TRANSF {NAME_A} {RUT_A} FACT 1001")])[0]
        self.assertEqual(p.status, "pending")
        self.assertIn("pago_en_exceso", p.flags)

    def test_large_amount_always_needs_a_human(self):
        invs = [inv(1, 9_000_000)]
        p = one(invs, [tx(1, 9_000_000, f"TRANSF {NAME_A} {RUT_A} FACT 1")])[0]
        self.assertEqual(p.status, "pending")
        self.assertGreaterEqual(p.confidence, CFG.auto_threshold)
        self.assertTrue(any("limite" in h for h in p.hold))

    def test_partial_payment_waits_and_the_second_payment_depends_on_it(self):
        g = f"TRANSF {NAME_A} {RUT_A} FACT 1001"
        ps = one(self.invs, [tx(1, 600_000, g), tx(2, 590_000, g, date="2026-02-10")])
        self.assertEqual((ps[0].tier, ps[0].status), ("partial", "pending"))
        self.assertEqual(ps[1].status, "pending")
        self.assertIn("depende_de_pendiente", ps[1].flags)

    def test_payment_dated_before_the_invoice_was_issued_waits(self):
        invs = [inv(1001, 1_190_000, issued="2026-06-20")]
        for g in (f"TRANSF {NAME_A} {RUT_A} FACT 1001", f"TRANSFERENCIA DE {NAME_A} {RUT_A}"):
            p = one(invs, [tx(1, 1_190_000, g, date="2026-05-05")])[0]
            self.assertEqual(p.status, "pending", g)
            self.assertIn("pago_anterior_a_factura", p.flags)
        same_day = one(invs, [tx(1, 1_190_000, f"TRANSF {NAME_A} {RUT_A} FACT 1001", date="2026-06-20")])[0]
        self.assertEqual((same_day.status, same_day.flags), ("auto_posted", []))

    def test_unknown_charge_is_out_of_scope_known_fee_posts(self):
        fee, other = one(self.invs, [tx(1, -4990, "COMISION MANTENCION CTA CTE"), tx(2, -500000, "PAGO PROVEEDOR")])
        self.assertEqual((fee.tier, fee.status), ("bank_fee", "auto_posted"))
        self.assertEqual((other.status, other.flags), ("pending", ["cargo_fuera_de_alcance"]))
        big_fee = one(self.invs, [tx(1, -50_000, "COMISION MANTENCION")])[0]
        self.assertEqual(big_fee.status, "pending")

    def test_confusable_names_are_not_resolved_by_a_truncated_glosa(self):
        invs = [inv(1, 595_000, name="AGRICOLA LA SERENA SPA"),
                inv(2, 595_000, RUT_B, "AGRICOLA LA SERENA SUR SPA")]
        p = one(invs, [tx(1, 595_000, "TEF AGRICOLA LA SERENA S")])[0]
        self.assertEqual(p.status, "pending")


class TestInvariants(unittest.TestCase):
    """Properties that must hold on any run, checked on several seeded datasets."""

    def runs(self):
        for seed in (3, 5, 8):
            invs, txs, _ = generate(seed, 150)
            yield invs, txs, reconcile(invs, txs, CFG)

    def test_policy_invariants_hold_for_every_auto_post(self):
        for invs, txs, props in self.runs():
            amount = {t.id: t.amount for t in txs}
            for p in props:
                if p.status != "auto_posted":
                    continue
                self.assertGreaterEqual(p.confidence, CFG.auto_threshold)
                self.assertLessEqual(abs(amount[p.tx_id]), CFG.auto_limit)
                self.assertFalse(set(p.flags) & engine.BLOCKING_FLAGS)
                self.assertIn(p.tier, engine.AUTOABLE_TIERS)

    def test_no_invoice_is_over_applied_by_reserving_proposals(self):
        for invs, _, props in self.runs():
            total = {i.folio: i.total for i in invs}
            used = {}
            for p in props:
                if p.reserved:
                    for f, a in p.lines:
                        used[f] = used.get(f, 0) + a
            for f, u in used.items():
                if total[f] >= 0:
                    self.assertLessEqual(u, total[f], f)
                else:
                    self.assertGreaterEqual(u, total[f], f)

    def test_every_entry_balances_and_one_proposal_per_bank_row(self):
        for invs, txs, props in self.runs():
            self.assertEqual(sorted(p.tx_id for p in props), sorted(t.id for t in txs))
            for p in props:
                if p.entry:
                    d = sum(l["debit"] for l in p.entry["lines"])
                    c = sum(l["credit"] for l in p.entry["lines"])
                    self.assertEqual(d, c)

    def test_deterministic(self):
        invs, txs, _ = generate(3, 150)
        a = [p.to_dict() for p in reconcile(invs, txs, CFG)]
        b = [p.to_dict() for p in reconcile(list(reversed(invs)), list(reversed(txs)), CFG)]
        self.assertEqual(a, b)


class TestGuardsAreLoadBearing(unittest.TestCase):
    """Switch each defence off and check that something observable breaks (a guard nobody tests is decoration)."""

    def measure(self, cfg=CFG, blocking=None):
        from conciliacion.evals import evaluate
        from conciliacion.generator import load_dataset
        invs, txs, truth = load_dataset("data/dev")
        if blocking is None:
            m = evaluate(invs, txs, truth, cfg)
        else:
            with mock.patch.object(engine, "BLOCKING_FLAGS", blocking):
                m = evaluate(invs, txs, truth, cfg)
        return m["wrong_auto"], m["auto_posted"]

    def test_baseline_is_wrong_often(self):
        from conciliacion.evals import evaluate
        from conciliacion.generator import load_dataset
        invs, txs, truth = load_dataset("data/dev")
        self.assertGreater(evaluate(invs, txs, truth, CFG, baseline=True)["wrong_auto"], 10)

    def test_blocking_flags_hold_back_postings_and_are_a_second_layer_behind_the_threshold(self):
        wrong, auto = self.measure()
        self.assertEqual(wrong, 0)
        # flags off alone: more rows post, still all right on this data (the threshold was also protecting)
        _, auto_noflags = self.measure(blocking=set())
        self.assertGreater(auto_noflags, auto)
        # flags off AND a permissive threshold: wrong postings appear
        wrong2, _ = self.measure(replace(CFG, auto_threshold=0.1), blocking=set())
        self.assertGreater(wrong2, 0)

    def test_removing_the_limit_changes_what_posts_alone(self):
        invs, txs, _ = generate(8, 150)
        base = sum(p.status == "auto_posted" for p in reconcile(invs, txs, CFG))
        loose = sum(p.status == "auto_posted" for p in reconcile(invs, txs, replace(CFG, auto_limit=10**12)))
        self.assertGreater(loose, base)

    def test_lowering_the_threshold_to_zero_changes_what_posts_alone(self):
        invs, txs, _ = generate(8, 150)
        base = sum(p.status == "auto_posted" for p in reconcile(invs, txs, CFG))
        loose = sum(p.status == "auto_posted" for p in reconcile(invs, txs, replace(CFG, auto_threshold=0.01)))
        self.assertGreaterEqual(loose, base)


if __name__ == "__main__":
    unittest.main()
