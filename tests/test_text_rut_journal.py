import random
import unittest

from conciliacion import journal
from conciliacion.rut import check_digit, is_valid_rut, make_rut, split_ruts
from conciliacion.text import core_name, extract_folios, name_score, normalize


class TestRut(unittest.TestCase):
    def test_check_digit(self):
        self.assertEqual(check_digit(12345678), "5")
        self.assertEqual(check_digit(76123456), check_digit("76123456"))
        self.assertTrue(is_valid_rut(make_rut(12345678)))
        self.assertFalse(is_valid_rut("12345678-0"))

    def test_dotted_and_plain_ruts_are_found_and_blanked(self):
        dotted = "12.345.678-5"
        found, rest = split_ruts(f"TRANSF {dotted} FACT 1234")
        self.assertEqual(found, ["12345678-5"])
        self.assertNotIn("345", rest)
        self.assertIn("1234", rest)
        self.assertEqual(split_ruts("PAGO 12345678-5")[0], ["12345678-5"])

    def test_invalid_check_digit_is_not_a_rut(self):
        self.assertEqual(split_ruts("PAGO 12345678-0")[0], [])


class TestFolios(unittest.TestCase):
    def test_patterns(self):
        cases = {"TRANSF FACT 14234": [14234], "TEF PAGO FACTURA 14234": [14234], "F13873 COMERCIAL": [13873],
                 "FAC 1234, 1235 Y 1236": [1234, 1235, 1236], "FOLIO 1234-1235": [1234, 1235],
                 "PAGO FACTURA 14441 14443 14445": [14441, 14443, 14445], "FACT N 5555": [5555]}
        for g, want in cases.items():
            self.assertEqual(extract_folios(normalize(g)), want, g)

    def test_cheque_and_free_numbers_are_not_folios(self):
        self.assertEqual(extract_folios(normalize("DEP EN CHEQUE 123456")), [])
        self.assertEqual(extract_folios(normalize("TRANSF RECIBIDA 987654")), [])

    def test_transf_is_not_the_F_keyword(self):
        self.assertEqual(extract_folios(normalize("TRANSF 1234 ABC")), [])


class TestNames(unittest.TestCase):
    def test_truncated_name_still_matches_by_prefix(self):
        core = core_name("COMERCIAL LOS ANDES SPA")
        self.assertEqual(core, "COMERCIAL LOS ANDES")
        self.assertGreater(name_score(normalize("TRANSF COMERCIAL LOS AN"), core, 12), 0.6)
        self.assertEqual(name_score(normalize("TRANSF FERRETERIA EL ROBLE"), core, 12), 0.0)

    def test_typo_in_the_middle_gets_a_discounted_score(self):
        core = core_name("COMERCIAL LOS ANDES SPA")
        s = name_score(normalize("TRANSF COMERCIAL LSO ANDES"), core, 8)
        self.assertTrue(0.0 < s < 1.0)


class TestJournalProperty(unittest.TestCase):
    def test_settlement_entries_always_balance(self):
        rng = random.Random(1234)
        for _ in range(4000):
            lines = []
            for f in range(rng.randrange(1, 6)):
                amt = rng.randrange(1, 90_000_000)
                lines.append((10_000 + f, -amt // rng.randrange(2, 9) if rng.random() < 0.2 else amt))
            applied = sum(a for _, a in lines)
            bank = applied + rng.choice([0, 0, rng.randrange(-600, 601), rng.randrange(-5, 6)])
            if bank <= 0:
                continue
            e = journal.settlement_entry(bank, lines, 5)
            d = sum(l["debit"] for l in e["lines"])
            c = sum(l["credit"] for l in e["lines"])
            self.assertEqual(d, c)
            self.assertEqual(e["residual"], applied - bank)
            self.assertTrue(all(l["debit"] >= 0 and l["credit"] >= 0 and not (l["debit"] and l["credit"])
                                for l in e["lines"]))

    def test_residual_goes_to_a_named_account(self):
        e = journal.settlement_entry(1_000_000 - 300, [(1, 1_000_000)], 5)
        self.assertIn(journal.GASTOS_BANC, [l["account"] for l in e["lines"]])
        e = journal.settlement_entry(1_000_000 - 2, [(1, 1_000_000)], 5)
        self.assertIn(journal.REDONDEO, [l["account"] for l in e["lines"]])
        e = journal.settlement_entry(1_000_000 + 4000, [(1, 1_000_000)], 5)
        self.assertIn(journal.ANTICIPOS, [l["account"] for l in e["lines"]])

    def test_unbalanced_entry_cannot_be_built_or_checked(self):
        with self.assertRaises(journal.UnbalancedEntry):
            journal.check_balanced({"lines": [{"debit": 10, "credit": 0}, {"debit": 0, "credit": 9}]})
        with self.assertRaises(journal.UnbalancedEntry):
            journal.settlement_entry(0, [(1, 10)], 5)
        with self.assertRaises(journal.UnbalancedEntry):
            journal.bank_fee_entry(100)

    def test_credit_note_is_a_debit_to_customers(self):
        e = journal.settlement_entry(750, [(1, 1000), (2, -250)], 5)
        self.assertEqual([l["debit"] for l in e["lines"] if l["account"] == journal.CLIENTES and l["debit"]], [250])
