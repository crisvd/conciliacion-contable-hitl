import os
import tempfile
import unittest

from conciliacion.engine import reconcile
from conciliacion.store import ReviewError, Store
from tests.helpers import CFG, NAME_A, RUT_A, inv, tx


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "t.db")
        self.n = 0
        self.st = Store(self.path, clock=self._clock)
        self.invs = [inv(1001, 1_190_000), inv(1002, 595_000), inv(1003, 238_000)]

    def tearDown(self):
        self.st.close()
        self.dir.cleanup()

    def _clock(self):
        self.n += 1
        return f"2026-03-01T00:00:{self.n:02d}Z"

    def run_batch(self, txs):
        self.st.load(self.invs, txs)
        todo = self.st.new_txs()
        self.st.save(reconcile(self.st.invoices(), todo, CFG, applied=self.st.applied()))


class TestReview(StoreCase):
    def test_approve_a_pending_proposal(self):
        self.run_batch([tx(1, 595_000, "TRANSF FACT 1002")])     # no RUT -> below threshold
        p = self.st.get("P-T0001")
        self.assertEqual(p.status, "pending")
        self.st.approve("P-T0001", "ana", "confirmado con el cliente")
        self.assertEqual(self.st.get("P-T0001").status, "approved")
        self.assertEqual(self.st.counts(), {"approved": 1})

    def test_actor_and_note_are_mandatory(self):
        self.run_batch([tx(1, 595_000, "TRANSF FACT 1002")])
        for actor, note in (("", "x"), ("ana", ""), ("  ", "x"), ("ana", "  ")):
            with self.assertRaises(ReviewError):
                self.st.approve("P-T0001", actor, note)
        self.assertEqual(self.st.get("P-T0001").status, "pending")

    def test_only_pending_can_be_reviewed_and_never_twice(self):
        self.run_batch([tx(1, 595_000, "TRANSF FACT 1002")])
        self.st.approve("P-T0001", "ana", "ok")
        with self.assertRaises(ReviewError):
            self.st.approve("P-T0001", "ana", "otra vez")
        with self.assertRaises(ReviewError):
            self.st.reject("P-T0001", "ana", "no")

    def test_auto_posted_cannot_be_approved_or_rejected_through_review(self):
        self.run_batch([tx(1, 595_000, f"TRANSF {NAME_A} {RUT_A} FACT 1002")])
        self.assertEqual(self.st.get("P-T0001").status, "auto_posted")
        with self.assertRaises(ReviewError):
            self.st.reject("P-T0001", "ana", "no")

    def test_reject_releases_the_invoice_and_returns_the_row_to_unmatched(self):
        self.run_batch([tx(1, 595_000, "TRANSF FACT 1002")])
        self.assertEqual(self.st.applied(), {1002: 595_000})
        self.st.reject("P-T0001", "ana", "era otro cliente")
        self.assertEqual(self.st.applied(), {})
        self.assertEqual([t.id for t in self.st.unmatched()], ["T0001"])

    def test_nothing_to_post_means_approve_is_refused(self):
        self.run_batch([tx(1, 77_777, "ABONO INTERESES GANADOS")])
        with self.assertRaises(ReviewError):
            self.st.approve("P-T0001", "ana", "ok")

    def test_approval_is_refused_when_the_invoice_was_taken_meanwhile(self):
        self.run_batch([tx(1, 595_000, "TRANSF FACT 1002")])
        # another proposal consumes folio 1002 behind the back of the first one
        self.st.db.execute("INSERT INTO proposals VALUES('X','TX','exact_folio',.9,'',0,'[]','[]','approved','[]',NULL,1,'x','x')")
        self.st.db.execute("INSERT INTO proposal_lines VALUES('X',1002,595000)")
        with self.assertRaises(ReviewError):
            self.st.approve("P-T0001", "ana", "ok")


class TestReassign(StoreCase):
    def test_reviewer_chooses_the_invoices_and_the_entry_is_rebuilt(self):
        self.run_batch([tx(1, 833_000, "TRANSFERENCIA DE CLIENTE SIN NOMBRE")])
        self.st.reassign("P-T0001", "ana", "pago de 1002 y 1003", [(1002, 595_000), (1003, 238_000)], CFG)
        p = self.st.get("P-T0001")
        self.assertEqual((p.status, sorted(f for f, _ in p.lines)), ("approved", [1002, 1003]))
        self.assertEqual(sum(l["debit"] for l in p.entry["lines"]), sum(l["credit"] for l in p.entry["lines"]))

    def test_reassign_cannot_over_apply_or_use_unknown_folios(self):
        self.run_batch([tx(1, 900_000, "TRANSFERENCIA SIN DATOS")])
        for lines in ([(1002, 900_000)], [(9999, 900_000)], [(1002, 0)]):
            with self.assertRaises(ReviewError):
                self.st.reassign("P-T0001", "ana", "x", lines, CFG)
        self.assertEqual(self.st.get("P-T0001").status, "pending")

    def test_large_residual_needs_an_explicit_flag(self):
        self.run_batch([tx(1, 580_000, "TRANSFERENCIA SIN DATOS")])
        with self.assertRaises(ReviewError):
            self.st.reassign("P-T0001", "ana", "x", [(1002, 595_000)], CFG)
        self.st.reassign("P-T0001", "ana", "x", [(1002, 595_000)], CFG, accept_residual=True)
        self.assertEqual(self.st.get("P-T0001").residual, 15_000)

    def test_cancelled_invoice_cannot_be_settled_by_hand(self):
        self.invs.append(inv(1004, 119_000, kind="anulada"))
        self.run_batch([tx(1, 119_000, "TRANSFERENCIA SIN DATOS")])
        with self.assertRaises(ReviewError):
            self.st.reassign("P-T0001", "ana", "x", [(1004, 119_000)], CFG)


class TestAudit(StoreCase):
    def test_every_decision_leaves_a_chained_audit_row(self):
        self.run_batch([tx(1, 595_000, "TRANSF FACT 1002"), tx(2, 238_000, f"TRANSF {NAME_A} {RUT_A} FACT 1003")])
        self.st.approve("P-T0001", "ana", "ok")
        rows = self.st.audit_rows(50)
        self.assertEqual([r["action"] for r in rows], ["queued", "auto_post", "approve"])
        self.assertEqual(self.st.verify_audit(), (True, None))

    def test_editing_deleting_or_reordering_a_row_breaks_the_chain(self):
        self.run_batch([tx(1, 595_000, "TRANSF FACT 1002"), tx(2, 238_000, "TRANSF FACT 1003")])
        self.st.approve("P-T0001", "ana", "ok")
        self.st.db.execute("UPDATE audit SET actor='mallory' WHERE seq=3")
        self.assertEqual(self.st.verify_audit(), (False, 3))
        self.st.db.execute("UPDATE audit SET actor='ana' WHERE seq=3")
        self.assertEqual(self.st.verify_audit(), (True, None))
        self.st.db.execute("DELETE FROM audit WHERE seq=2")
        self.assertFalse(self.st.verify_audit()[0])

    def test_rerunning_a_batch_is_idempotent(self):
        txs = [tx(1, 595_000, f"TRANSF {NAME_A} {RUT_A} FACT 1002")]
        self.run_batch(txs)
        before = self.st.counts()
        self.run_batch(txs)
        self.assertEqual(self.st.counts(), before)
        self.assertEqual(len(self.st.audit_rows(50)), 1)

    def test_second_batch_respects_what_the_first_one_applied(self):
        self.run_batch([tx(1, 595_000, f"TRANSF {NAME_A} {RUT_A} FACT 1002")])
        self.run_batch([tx(2, 595_000, f"TRANSF {NAME_A} {RUT_A} FACT 1002", date="2026-03-02")])
        self.assertEqual(self.st.get("P-T0002").status, "pending")
        self.assertIn("factura_ya_cubierta", self.st.get("P-T0002").flags)


class TestPanel(StoreCase):
    def test_panel_escapes_html_and_reports_the_chain(self):
        from conciliacion.panel import render
        self.run_batch([tx(1, 595_000, "<script>alert(1)</script> FACT 1002")])
        html = render(self.st)
        self.assertNotIn("<script>alert", html)
        self.assertIn("&lt;script&gt;", html)
        self.assertIn("intacta", html)
        self.assertIn("P-T0001", html)


if __name__ == "__main__":
    unittest.main()
