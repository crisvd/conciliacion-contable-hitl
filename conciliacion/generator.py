"""Seeded synthetic dataset with known ground truth.

Everything here is invented: companies, RUTs (valid check digit), amounts and glosas. The point is
that every bank row has a *known* correct outcome, so the matcher and the policy can be scored.
The generator and the matcher were written by the same author: the dataset is as hard as the author
imagined it, which is a limit, not a guarantee (see README).
"""
from __future__ import annotations

import csv
import json
import math
import random
from datetime import date, timedelta
from pathlib import Path

from .models import BankTx, Invoice
from .rut import make_rut
from .text import normalize

FIRST = ["COMERCIAL", "DISTRIBUIDORA", "CONSTRUCTORA", "AGRICOLA", "TRANSPORTES", "INVERSIONES",
         "SERVICIOS", "FERRETERIA", "IMPORTADORA", "PANADERIA", "LOGISTICA", "ALIMENTOS"]
SECOND = ["LOS ANDES", "EL ROBLE", "SANTA ROSA", "PACIFICO", "LAS CONDES", "MAIPO", "ARAUCO", "COPIAPO",
          "NORTE GRANDE", "CENTRAL", "LA SERENA", "RIO BUENO", "VALLE VERDE", "SAN PEDRO", "LOS LAGOS"]
FEE_GLOSAS = ["COMISION MANTENCION CTA CTE", "COMISION TRANSFERENCIAS", "IMPUESTO LEY 3475 TIMBRES",
              "IVA COMISION BANCARIA"]
OTHER_DEBITS = ["PAGO PROVEEDOR SERVICIOS INFORMATICOS", "PAGO REMUNERACIONES", "TEF A PROVEEDOR TRANSPORTE",
                "PAGO ARRIENDO OFICINA"]
NO_LINK_KINDS = {"duplicate", "anulada_paid", "unknown_deposit", "out_of_scope"}
AUTOMATABLE_KINDS = {"exact_id", "exact_name", "grouped", "nc_grouped", "tolerance", "bank_fee"}
ESCALATE_KINDS = {"partial", "ambiguous_twin", "wrong_folio", "short_pay"} | NO_LINK_KINDS
END = 130  # days in the statement period


def _typo(rng, s):
    if len(s) < 6:
        return s
    i = rng.randrange(2, len(s) - 2)
    return s[:i] + s[i + 1] + s[i] + s[i + 2:]


class Generator:
    def __init__(self, seed: int, n_stories: int = 300):
        self.rng = random.Random(seed)
        self.n = n_stories
        self.start = date(2026, 1, 1)
        self.folio = 10_000 + self.rng.randrange(0, 5000)
        self.customers = []        # (rut, name)
        self.invoices: list[Invoice] = []
        self.rows = []             # (sortkey, amount, glosa, kind, folios)

    # ---- master data -----------------------------------------------------------------------
    def _customers(self):
        rng = self.rng
        names = set()
        base = 76_100_000 + rng.randrange(0, 800_000) * 10
        while len(names) < 30:
            names.add(f"{rng.choice(FIRST)} {rng.choice(SECOND)}")
        names = sorted(names)
        # deliberately confusable pairs: one name is a prefix of another
        for n in names[:6]:
            names.append(f"{n} SUR")
        suff = ["SPA", "LTDA", "SA"]
        for i, n in enumerate(names):
            self.customers.append((make_rut(base + i * 7919), f"{n} {suff[i % 3]}"))

    def _invoice(self, cust, issued: date, net=None, kind="factura", ref=None, total_override=None):
        rng = self.rng
        if net is None:
            if rng.random() < 0.25:     # round list prices: many customers owe exactly the same total
                net = rng.choice([100_000, 150_000, 200_000, 250_000, 300_000, 500_000, 1_000_000, 2_000_000])
            else:
                net = int(round(math.exp(rng.uniform(math.log(60_000), math.log(6_000_000))), -2))
        iva = int(net * 19 / 100 + 0.5)
        sign = -1 if kind == "nota_credito" else 1
        self.folio += rng.randrange(1, 4)
        inv = Invoice(self.folio, cust[0], cust[1], issued.isoformat(), sign * net, sign * iva,
                      sign * (net + iva), kind, ref)
        self.invoices.append(inv)
        return inv

    # ---- glosas ----------------------------------------------------------------------------
    def _name_for_glosa(self, name, trunc_p=0.4, typo_p=0.1):
        rng = self.rng
        n = normalize(name)
        if rng.random() < trunc_p:
            n = n[: rng.randrange(16, 25)].rstrip()
        if rng.random() < typo_p:
            n = _typo(rng, n)
        return n

    def _glosa(self, cust, folios, with_rut_p, style=None, trunc_p=0.4, typo_p=0.1):
        rng = self.rng
        name = self._name_for_glosa(cust[1], trunc_p, typo_p)
        rut = cust[0] if rng.random() < with_rut_p else None
        fol = ""
        if folios:
            joined = rng.choice([", ", " ", " Y ", "-"]).join(str(f) for f in folios) if len(folios) > 1 \
                else str(folios[0])
            fol = rng.choice(["FACT ", "PAGO FACTURA ", "FAC ", "FOLIO ", "F"]) + joined
        style = style or rng.choice(["A", "B", "C"])
        parts = {"A": ["TRANSF DE", name, rut, fol], "B": ["TEF", name, fol], "C": [fol, name, rut],
                 "D": ["TRANSFERENCIA DE", name, rut]}[style]
        return " ".join(p for p in parts if p)

    def _pay_date(self, issued: date):
        return min(issued + timedelta(days=self.rng.randrange(5, 41)), self.start + timedelta(days=END))

    def _row(self, when: date, amount, glosa, kind, folios):
        self.rows.append([when.isoformat(), len(self.rows), amount, glosa, kind, list(folios)])

    # ---- stories ---------------------------------------------------------------------------
    def build(self):
        rng = self.rng
        self._customers()
        kinds = (["exact_id"] * 38 + ["exact_name"] * 10 + ["tolerance"] * 8 + ["grouped"] * 8 + ["nc_grouped"] * 3
                 + ["partial"] * 5 + ["unpaid"] * 13 + ["anulada_paid"] * 2 + ["ambiguous_twin"] * 4
                 + ["wrong_folio"] * 3 + ["short_pay"] * 3 + ["unknown_deposit"] * 5)
        for _ in range(self.n):
            kind = rng.choice(kinds)
            cust = rng.choice(self.customers)
            issued = self.start + timedelta(days=rng.randrange(0, 85))
            getattr(self, f"_s_{kind}")(cust, issued)
        self._fees()
        return self._finish()

    def _s_exact_id(self, cust, issued):
        inv = self._invoice(cust, issued)
        g = self._glosa(cust, [inv.folio], 0.5)
        self._row(self._pay_date(issued), inv.total, g, "exact_id", [inv.folio])

    def _s_exact_name(self, cust, issued):
        inv = self._invoice(cust, issued)
        g = self._glosa(cust, [], 0.4, style="D", trunc_p=0.35, typo_p=0.08)
        self._row(self._pay_date(issued), inv.total, g, "exact_name", [inv.folio])

    def _s_tolerance(self, cust, issued):
        rng = self.rng
        inv = self._invoice(cust, issued)
        delta = rng.choice([rng.randrange(1, 4), rng.randrange(150, 451)])
        g = self._glosa(cust, [inv.folio], 0.6)
        self._row(self._pay_date(issued), inv.total - delta, g, "tolerance", [inv.folio])

    def _s_short_pay(self, cust, issued):
        inv = self._invoice(cust, issued)
        delta = self.rng.randrange(900, 4000)
        g = self._glosa(cust, [inv.folio], 0.6)
        self._row(self._pay_date(issued), inv.total - delta, g, "short_pay", [inv.folio])

    def _s_grouped(self, cust, issued):
        rng = self.rng
        invs = [self._invoice(cust, issued + timedelta(days=rng.randrange(0, 12))) for _ in range(rng.randrange(2, 5))]
        cite = rng.random() < 0.6
        g = self._glosa(cust, [i.folio for i in invs] if cite else [], 0.5, style=None if cite else "D")
        self._row(self._pay_date(max(date.fromisoformat(i.issued) for i in invs)), sum(i.total for i in invs),
                  g, "grouped", [i.folio for i in invs])

    def _s_nc_grouped(self, cust, issued):
        inv = self._invoice(cust, issued)
        nc = self._invoice(cust, issued + timedelta(days=3), net=max(1000, abs(inv.net) // 4), kind="nota_credito",
                           ref=inv.folio)
        g = self._glosa(cust, [inv.folio], 0.5)
        self._row(self._pay_date(issued + timedelta(days=3)), inv.total + nc.total, g, "nc_grouped",
                  [inv.folio, nc.folio])

    def _s_partial(self, cust, issued):
        rng = self.rng
        inv = self._invoice(cust, issued)
        p1 = int(round(inv.total * rng.uniform(0.4, 0.7), -3))
        d1 = self._pay_date(issued)
        self._row(d1, p1, self._glosa(cust, [inv.folio], 0.5), "partial", [inv.folio])
        self._row(min(d1 + timedelta(days=rng.randrange(8, 25)), self.start + timedelta(days=END)),
                  inv.total - p1, self._glosa(cust, [inv.folio], 0.5), "partial", [inv.folio])

    def _s_unpaid(self, cust, issued):
        self._invoice(cust, issued)

    def _s_anulada_paid(self, cust, issued):
        inv = self._invoice(cust, issued, kind="anulada")
        self._row(self._pay_date(issued), inv.total, self._glosa(cust, [inv.folio], 0.5), "anulada_paid", [])

    def _s_ambiguous_twin(self, cust, issued):
        rng = self.rng
        net = int(round(math.exp(rng.uniform(math.log(80_000), math.log(2_000_000))), -2))
        a = self._invoice(cust, issued, net=net)
        b = self._invoice(cust, issued + timedelta(days=rng.randrange(1, 10)), net=net)
        paid = rng.choice([a, b])
        self._row(self._pay_date(issued + timedelta(days=10)), paid.total,
                  self._glosa(cust, [], 0.5, style="D"), "ambiguous_twin", [paid.folio])

    def _s_wrong_folio(self, cust, issued):
        rng = self.rng
        inv = self._invoice(cust, issued)
        others = [i for i in self.invoices if i.rut != cust[0]]
        if not others:
            self._row(self._pay_date(issued), inv.total, self._glosa(cust, [inv.folio], 0.7), "exact_id", [inv.folio])
            return
        wrong = rng.choice(others)
        self._row(self._pay_date(issued), inv.total, self._glosa(cust, [wrong.folio], 0.7), "wrong_folio", [inv.folio])

    def _s_unknown_deposit(self, cust, issued):
        rng = self.rng
        when = issued + timedelta(days=rng.randrange(0, 40))
        choice = rng.randrange(4)
        if choice == 0:
            self._row(when, rng.randrange(500, 20_000), "ABONO INTERESES GANADOS", "unknown_deposit", [])
        elif choice == 1:
            self._row(when, int(round(rng.uniform(100_000, 3_000_000), -3)), f"DEP EN CHEQUE {rng.randrange(1000, 99999)}",
                      "unknown_deposit", [])
        elif choice == 2:
            other = make_rut(88_000_000 + rng.randrange(0, 90_000) * 11)
            self._row(when, int(round(rng.uniform(100_000, 3_000_000), -3)),
                      f"TRANSF DE INVERSIONES DESCONOCIDA {other}", "unknown_deposit", [])
        else:   # hard negative: an unidentified deposit whose amount equals some open invoice
            inv = self._invoice(rng.choice(self.customers), issued)
            self._row(when, inv.total, f"TRANSF RECIBIDA {rng.randrange(100000, 999999)}", "unknown_deposit", [])

    def _fees(self):
        rng = self.rng
        for _ in range(max(6, self.n // 25)):
            when = self.start + timedelta(days=rng.randrange(0, END))
            self._row(when, -rng.randrange(900, 9900), rng.choice(FEE_GLOSAS), "bank_fee", [])
        for _ in range(max(4, self.n // 40)):
            when = self.start + timedelta(days=rng.randrange(0, END))
            self._row(when, -int(round(rng.uniform(50_000, 900_000), -3)), rng.choice(OTHER_DEBITS), "out_of_scope", [])

    def _finish(self):
        rng = self.rng
        rows = sorted(self.rows, key=lambda r: (r[0], r[1]))
        out = []
        for r in rows:       # exact re-exports of the same line (overlapping statement downloads)
            out.append(r)
            if r[2] > 0 and r[4] in {"exact_id", "exact_name", "grouped"} and rng.random() < 0.05:
                out.append([r[0], r[1], r[2], r[3], "duplicate", []])
        txs, truth = [], []
        for n, (d, _, amount, glosa, kind, folios) in enumerate(out, 1):
            tid = f"T{n:04d}"
            txs.append(BankTx(tid, d, amount, glosa))
            truth.append({"tx": tid, "kind": kind, "folios": folios})
        invs = sorted(self.invoices, key=lambda i: i.folio)
        return invs, txs, truth


def generate(seed: int, n_stories: int = 300):
    return Generator(seed, n_stories).build()


def write_dataset(seed: int, out_dir: str, n_stories: int = 300) -> dict:
    invs, txs, truth = generate(seed, n_stories)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "invoices.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["folio", "rut", "name", "issued", "net", "iva", "total", "kind", "ref_folio"])
        for i in invs:
            w.writerow([i.folio, i.rut, i.name, i.issued, i.net, i.iva, i.total, i.kind, i.ref_folio or ""])
    with open(out / "bank.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["id", "date", "amount", "glosa"])
        for t in txs:
            w.writerow([t.id, t.date, t.amount, t.glosa])
    (out / "truth.json").write_text(json.dumps(truth, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"invoices": len(invs), "bank_rows": len(txs)}


def load_dataset(path: str):
    p = Path(path)
    invs = []
    with open(p / "invoices.csv", newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            invs.append(Invoice(int(r["folio"]), r["rut"], r["name"], r["issued"], int(r["net"]), int(r["iva"]),
                                int(r["total"]), r["kind"], int(r["ref_folio"]) if r["ref_folio"] else None))
    txs = []
    with open(p / "bank.csv", newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            txs.append(BankTx(r["id"], r["date"], int(r["amount"]), r["glosa"]))
    truth = json.loads((p / "truth.json").read_text(encoding="utf-8")) if (p / "truth.json").exists() else []
    return invs, txs, truth
