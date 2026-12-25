"""Journal entries. An entry that does not balance cannot be built, stored or approved."""
from __future__ import annotations

BANCO, CLIENTES, GASTOS_BANC, REDONDEO, ANTICIPOS = "1101", "1201", "5301", "5390", "2101"
NAMES = {BANCO: "Banco", CLIENTES: "Clientes", GASTOS_BANC: "Gastos bancarios",
         REDONDEO: "Diferencia de redondeo", ANTICIPOS: "Anticipos de clientes"}


class UnbalancedEntry(ValueError):
    pass


def _line(account: str, debit: int = 0, credit: int = 0, memo: str = "") -> dict:
    if debit < 0 or credit < 0 or (debit and credit):
        raise UnbalancedEntry("a line has either a debit or a credit, both non-negative")
    return {"account": account, "name": NAMES[account], "debit": debit, "credit": credit, "memo": memo}


def check_balanced(entry: dict) -> dict:
    d = sum(l["debit"] for l in entry["lines"])
    c = sum(l["credit"] for l in entry["lines"])
    if d != c or d == 0:
        raise UnbalancedEntry(f"debits {d} != credits {c}")
    return entry


def settlement_entry(bank_amount: int, lines, rounding_max: int, memo: str = "") -> dict:
    """Cash received `bank_amount` (> 0) applied to invoices.

    lines: [(folio, applied_amount)]; applied is positive for a factura and negative for a credit note.
    The residual (applied - bank) is never invented: it goes to a named account, so the entry balances
    by construction and a human can see what was absorbed.
    """
    if bank_amount <= 0:
        raise UnbalancedEntry("settlement needs a positive bank amount")
    out = [_line(BANCO, debit=bank_amount, memo=memo)]
    applied = 0
    for folio, amt in lines:
        applied += amt
        if amt >= 0:
            out.append(_line(CLIENTES, credit=amt, memo=f"folio {folio}"))
        else:
            out.append(_line(CLIENTES, debit=-amt, memo=f"nota de credito {folio}"))
    residual = applied - bank_amount
    if residual > 0:      # customer paid less than applied
        acct = REDONDEO if residual <= rounding_max else GASTOS_BANC
        out.append(_line(acct, debit=residual, memo="residual"))
    elif residual < 0:    # customer paid more than applied
        acct = REDONDEO if -residual <= rounding_max else ANTICIPOS
        out.append(_line(acct, credit=-residual, memo="residual"))
    return check_balanced({"lines": out, "residual": residual, "memo": memo})


def bank_fee_entry(amount: int, memo: str = "") -> dict:
    """Bank charge (amount < 0): expense against the bank account."""
    if amount >= 0:
        raise UnbalancedEntry("a bank fee is a charge (negative amount)")
    return check_balanced({"lines": [_line(GASTOS_BANC, debit=-amount, memo=memo),
                                     _line(BANCO, credit=-amount, memo=memo)],
                           "residual": 0, "memo": memo})
