"""Tiered matcher + policy. Rules propose; the policy decides what may post alone.

Tiers (strongest evidence first): exact_folio, tolerance, customer_amount, subset, amount_only,
partial. Every proposal carries a confidence built from named evidence, a human-readable reason and
the flags that force a human. Nothing here calls a model: `Matcher` is the seam where one could be
plugged, but the policy below would still be the one deciding what posts alone.
"""
from __future__ import annotations

from collections import defaultdict
from itertools import combinations
from typing import Protocol

from . import journal
from .config import Config
from .models import BankTx, Invoice, Proposal
from .rut import split_ruts
from .text import core_name, extract_folios, name_score, normalize

BASE = {"exact_folio": 0.70, "tolerance": 0.60, "customer_amount": 0.55, "subset": 0.50,
        "partial": 0.50, "amount_only": 0.30, "bank_fee": 0.97, "none": 0.0}
AUTOABLE_TIERS = {"exact_folio", "tolerance", "customer_amount", "subset", "bank_fee"}
BLOCKING_FLAGS = {"ambiguo", "duplicado", "factura_anulada", "factura_ya_cubierta", "folio_de_otro_cliente",
                  "rut_desconocido", "pago_en_exceso", "pago_parcial", "monto_no_calza", "sin_identidad",
                  "cargo_fuera_de_alcance", "folio_inexistente", "cliente_ambiguo", "depende_de_pendiente",
                  "pago_anterior_a_factura"}


def confidence(tier: str, rut_hit: bool, name_state, ambiguous: bool) -> float:
    c = BASE[tier]
    if tier != "bank_fee":
        c += 0.20 if rut_hit else 0.0
        c += {"strong": 0.15, "weak": 0.06}.get(name_state, 0.0)
    if ambiguous:
        c *= 0.5
    return round(min(c, 0.99), 2)


class Ledger:
    """How much of each invoice is still free to be applied (applied or reserved by a proposal)."""

    def __init__(self, invoices, applied=None):
        self.inv = {i.folio: i for i in invoices}
        self.used = defaultdict(int, applied or {})

    def avail(self, folio: int) -> int:
        return self.inv[folio].total - self.used[folio]

    def open_items(self, rut: str):
        return sorted((i for i in self.inv.values() if i.rut == rut and i.payable and self.avail(i.folio) != 0),
                      key=lambda i: (i.issued, i.folio))

    def reserve(self, lines):
        for folio, amt in lines:
            self.used[folio] += amt


class Matcher(Protocol):
    def propose(self, tx: BankTx, ledger: Ledger, ctx: dict) -> Proposal: ...


class RuleMatcher:
    def __init__(self, cfg: Config, customers: dict):
        self.cfg = cfg
        self.customers = customers      # rut -> (name, core)

    # ---- identity of the payer -------------------------------------------------------------
    def _identify(self, g: str, ruts: list):
        cfg = self.cfg
        known = [r for r in dict.fromkeys(ruts) if r in self.customers]
        foreign = [r for r in dict.fromkeys(ruts) if r not in self.customers]
        scores = {r: name_score(g, core, cfg.name_min_prefix) for r, (_, core) in self.customers.items()}
        base = {"scores": scores, "ruts_known": known, "foreign": foreign}
        if len(known) == 1:
            s = scores[known[0]]
            state = "strong" if s >= cfg.name_strong else "weak" if s >= 0.5 else None
            return dict(base, cands=known, rut_hit=True, name_state=state, ambiguous=False)
        if len(known) > 1:
            return dict(base, cands=known, rut_hit=True, name_state=None, ambiguous=True)
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], -len(self.customers[kv[0]][1]), kv[0]))
        if not ranked or ranked[0][1] <= 0:
            return dict(base, cands=[], rut_hit=False, name_state=None, ambiguous=False)
        top, t1 = ranked[0]
        top_core = self.customers[top][1]
        # a customer whose whole name is a *prefix of the top's longer name* is not a rival when the glosa
        # contains the top's whole name; otherwise (truncated glosa) the pair is genuinely ambiguous
        rivals = [s for r, s in ranked[1:]
                  if not (t1 >= 0.999 and top_core.startswith(self.customers[r][1]) and s >= 0.999)]
        t2 = max(rivals, default=0.0)
        if t1 >= cfg.name_strong and t1 - t2 >= cfg.name_margin:
            return dict(base, cands=[top], rut_hit=False, name_state="strong", ambiguous=False)
        weak = [r for r, s in ranked if s >= cfg.name_weak][:3]
        if weak:
            return dict(base, cands=weak, rut_hit=False, name_state="weak", ambiguous=len(weak) > 1 or t1 >= cfg.name_strong)
        return dict(base, cands=[], rut_hit=False, name_state=None, ambiguous=False)

    def _subsets(self, ledger, items, amount):
        pool = items[: self.cfg.subset_pool]
        sols = []
        for size in range(1, self.cfg.subset_max + 1):
            for combo in combinations(pool, size):
                if sum(ledger.avail(i.folio) for i in combo) == amount:
                    sols.append(combo)
                    if len(sols) >= 20:
                        return sols
        return sols

    # ---- main entry ------------------------------------------------------------------------
    def propose(self, tx: BankTx, ledger: Ledger, ctx: dict) -> Proposal:
        cfg = self.cfg
        pid = f"P-{tx.id}"
        if tx.amount < 0:
            return self._charge(pid, tx)
        g = normalize(tx.glosa)
        key = (tx.date, tx.amount, g)
        if key in ctx["seen"]:
            first = ctx["seen"][key]
            return Proposal(pid, tx.id, "none", 0.0, f"mismo dia, monto y glosa que {first}: posible duplicado del export",
                            flags=["duplicado"])
        ctx["seen"][key] = tx.id

        ruts, rest = split_ruts(tx.glosa.upper())
        folios = extract_folios(normalize(rest))
        ident = self._identify(g, ruts)
        flags = []
        if ident["foreign"]:
            flags.append("rut_desconocido")
        hits = [f for f in folios if f in ledger.inv]
        if len(hits) < len(folios):
            flags.append("folio_inexistente")

        if hits:
            return self._by_folio(pid, tx, ledger, hits, ident, flags)
        return self._by_customer(pid, tx, ledger, ident, flags)

    # ---- folio evidence --------------------------------------------------------------------
    def _by_folio(self, pid, tx, ledger, hits, ident, flags):
        cfg = self.cfg
        reasons = [f"folio {', '.join(map(str, hits))} citado en la glosa"]
        invs = [ledger.inv[f] for f in hits]
        nc = [i for i in ledger.inv.values() if i.kind == "nota_credito" and i.ref_folio in hits
              and ledger.avail(i.folio) != 0]
        owners = {i.rut for i in invs}
        known = ident["ruts_known"]
        sc = min(ident["scores"][o] for o in owners)
        owner_name = "strong" if sc >= cfg.name_strong else "weak" if sc >= 0.5 else None
        if known and not set(known) & owners:
            flags.append("folio_de_otro_cliente")
            reasons.append("el RUT de la glosa no es el del dueno del folio")
        elif not known and ident["cands"] and not set(ident["cands"]) & owners and owner_name is None:
            flags.append("folio_de_otro_cliente")
            reasons.append("el nombre de la glosa es de otro cliente que el dueno del folio")
        elif len(owners) > 1:
            flags.append("folio_de_otro_cliente")
            reasons.append("los folios citados son de clientes distintos")
        if any(not i.payable for i in invs):
            flags.append("factura_anulada")
            reasons.append("incluye una factura anulada")
        used_up = [i.folio for i in invs if i.payable and ledger.avail(i.folio) == 0]
        if used_up:
            flags.append("factura_ya_cubierta")
            reasons.append(f"folio(s) {used_up} ya sin saldo")
        targets = [i for i in invs if i.payable and ledger.avail(i.folio) != 0]
        targets += [i for i in nc if i not in targets]
        if nc:
            reasons.append(f"incluye nota(s) de credito {[i.folio for i in nc]}")
        lines = [[i.folio, ledger.avail(i.folio)] for i in targets]
        s = sum(a for _, a in lines)
        rut_hit = bool(known) and owners <= set(known)
        name_state = owner_name
        if rut_hit:
            reasons.append("RUT de la glosa coincide con el del cliente")
        if name_state:
            reasons.append(f"nombre {name_state}")
        diff = s - tx.amount
        if not lines:
            return Proposal(pid, tx.id, "none", 0.0, "; ".join(reasons), flags=flags + ["monto_no_calza"])
        if diff == 0:
            tier, reasons = "exact_folio", reasons + ["monto exacto"]
        elif 0 < abs(diff) <= cfg.tol_abs:
            tier = "tolerance"
            reasons.append(f"diferencia de {abs(diff)} CLP dentro de tolerancia ({cfg.tol_abs})")
        elif len(hits) == 1 and 0 < tx.amount < s and not nc:
            tier = "partial"
            flags.append("pago_parcial")
            lines = [[hits[0], tx.amount]]
            diff = 0
            reasons.append(f"pago parcial: {tx.amount} de {s}")
        elif diff < 0:
            tier = "partial"
            flags.append("pago_en_exceso")
            reasons.append(f"pago excede el saldo en {-diff}")
        else:
            tier = "partial"
            flags.append("monto_no_calza")
            reasons.append(f"el monto queda {diff} bajo el saldo y no es un pago parcial claro")
        conf = confidence(tier, rut_hit, name_state, False)
        return Proposal(pid, tx.id, tier, conf, "; ".join(reasons), lines=lines, residual=diff, flags=flags)

    # ---- customer evidence ------------------------------------------------------------------
    def _by_customer(self, pid, tx, ledger, ident, flags):
        cfg = self.cfg
        cands = ident["cands"]
        if not cands:
            hits = sorted((i for i in ledger.inv.values() if i.payable and ledger.avail(i.folio) == tx.amount),
                          key=lambda i: (i.issued, i.folio))
            reason = "sin RUT, folio ni nombre reconocible en la glosa"
            if hits:
                reason += f"; {len(hits)} factura(s) abiertas con ese monto exacto (solo sugerencia)"
                return Proposal(pid, tx.id, "amount_only", confidence("amount_only", False, None, len(hits) > 1),
                                reason, lines=[[hits[0].folio, ledger.avail(hits[0].folio)]],
                                flags=flags + ["sin_identidad"] + (["ambiguo"] if len(hits) > 1 else []),
                                alternatives=[[h.folio] for h in hits[1:3]])
            return Proposal(pid, tx.id, "none", 0.0, reason, flags=flags + ["sin_identidad"])
        sols = []
        for r in cands:
            sols.extend(self._subsets(ledger, ledger.open_items(r), tx.amount))
        reasons = []
        if ident["rut_hit"]:
            reasons.append("RUT de la glosa coincide")
        if ident["name_state"]:
            reasons.append(f"nombre {ident['name_state']}")
        if ident["ambiguous"] and len(cands) > 1:
            flags.append("cliente_ambiguo")
            reasons.append(f"el nombre calza con {len(cands)} clientes")
        if sols:
            sols.sort(key=lambda c: (len(c), [i.issued for i in c], [i.folio for i in c]))
            best = sols[0]
            tier = "customer_amount" if len(best) == 1 else "subset"
            ambiguous = len(sols) > 1 or ident["ambiguous"]
            if len(sols) > 1:
                flags.append("ambiguo")
                reasons.append(f"{len(sols)} combinaciones de facturas suman ese monto")
            else:
                reasons.append("unica combinacion de facturas que suma el monto" if len(best) > 1
                               else "unica factura abierta con ese monto")
            lines = [[i.folio, ledger.avail(i.folio)] for i in best]
            alts = [[i.folio for i in c] for c in sols[1:3]]
            return Proposal(pid, tx.id, tier, confidence(tier, ident["rut_hit"], ident["name_state"], ambiguous),
                            "; ".join(reasons), lines=lines, flags=flags, alternatives=alts)
        # no exact subset: a single invoice within the tolerance, with customer evidence only
        near = [i for r in cands for i in ledger.open_items(r)
                if 0 < abs(ledger.avail(i.folio) - tx.amount) <= cfg.tol_abs]
        if len(near) == 1:
            i = near[0]
            diff = ledger.avail(i.folio) - tx.amount
            reasons.append(f"factura {i.folio} difiere en {abs(diff)} CLP (tolerancia {cfg.tol_abs}) sin folio en la glosa")
            return Proposal(pid, tx.id, "tolerance", confidence("tolerance", ident["rut_hit"], ident["name_state"],
                                                                True), "; ".join(reasons),
                            lines=[[i.folio, ledger.avail(i.folio)]], residual=diff,
                            flags=flags + ["ambiguo"])
        reasons.append("ninguna combinacion de facturas abiertas suma el monto")
        return Proposal(pid, tx.id, "none", 0.0, "; ".join(reasons), flags=flags + ["monto_no_calza"])

    def _charge(self, pid, tx):
        g = normalize(tx.glosa)
        if any(p in g for p in self.cfg.bank_fee_patterns) and -tx.amount <= self.cfg.bank_fee_max:
            return Proposal(pid, tx.id, "bank_fee", confidence("bank_fee", False, None, False),
                            "cargo con glosa de comision bancaria conocida y monto bajo el limite",
                            lines=[], flags=[])
        return Proposal(pid, tx.id, "none", 0.0, "cargo que no es una comision bancaria conocida (fuera de alcance)",
                        flags=["cargo_fuera_de_alcance"])


class AmountOnlyMatcher:
    """The naive baseline: first open invoice with the same total, always auto-posted."""

    def __init__(self, cfg: Config):
        self.cfg = cfg

    def propose(self, tx: BankTx, ledger: Ledger, ctx: dict) -> Proposal:
        pid = f"P-{tx.id}"
        if tx.amount > 0:
            for i in sorted(ledger.inv.values(), key=lambda i: (i.issued, i.folio)):
                if i.payable and ledger.avail(i.folio) == tx.amount:
                    return Proposal(pid, tx.id, "exact_folio", 0.99, "mismo monto", lines=[[i.folio, tx.amount]])
        return Proposal(pid, tx.id, "none", 0.0, "sin factura con ese monto", flags=["sin_identidad"])


# ---- policy ----------------------------------------------------------------------------------
def apply_policy(p: Proposal, tx: BankTx, cfg: Config) -> Proposal:
    """Decide auto_posted vs pending and build the entry when there is one. Fail closed."""
    hold = []
    if p.tier not in AUTOABLE_TIERS:
        hold.append(f"nivel '{p.tier}' nunca se contabiliza solo")
    if p.confidence < cfg.auto_threshold:
        hold.append(f"confianza {p.confidence} bajo el umbral {cfg.auto_threshold}")
    if abs(tx.amount) > cfg.auto_limit:
        hold.append(f"monto {abs(tx.amount)} sobre el limite {cfg.auto_limit}")
    blocking = sorted(set(p.flags) & BLOCKING_FLAGS)
    if blocking:
        hold.append("banderas: " + ", ".join(blocking))
    if p.tier == "tolerance" and abs(p.residual) > cfg.tol_abs:
        hold.append("residuo fuera de tolerancia")
    if p.tier != "bank_fee" and not p.lines:
        hold.append("no hay facturas que aplicar")
    entry = None
    if p.tier == "bank_fee":
        entry = journal.bank_fee_entry(tx.amount, memo=tx.glosa)
    elif p.lines:
        applied = sum(a for _, a in p.lines)
        if tx.amount > 0:
            entry = journal.settlement_entry(tx.amount, p.lines, cfg.rounding_max, memo=tx.glosa)
            p.residual = entry["residual"]
            if applied - tx.amount != p.residual:        # defensive: must agree with the engine's number
                hold.append("residuo inconsistente")
    p.entry = entry
    p.hold = hold
    p.status = "pending" if hold else "auto_posted"
    return p


def naive_policy(p: Proposal, tx: BankTx, cfg: Config) -> Proposal:
    """Baseline policy: whatever the matcher found posts alone. Exists only to be measured against."""
    if p.lines:
        p.entry = journal.settlement_entry(tx.amount, p.lines, cfg.rounding_max, memo=tx.glosa)
        p.status = "auto_posted"
    else:
        p.status, p.hold = "pending", ["sin candidato"]
    return p


def reconcile(invoices, txs, cfg: Config, applied=None, matcher=None, policy=None):
    """Pure function: invoices + bank rows (+ amounts already applied) -> proposals with policy applied."""
    ledger = Ledger(invoices, applied)
    if matcher is None:
        customers = {}
        for i in invoices:
            customers.setdefault(i.rut, (i.name, core_name(i.name)))
        matcher = RuleMatcher(cfg, customers)
    ctx = {"seen": {}}
    out = []
    held = set()        # invoices touched by a proposal that is still waiting for a human
    for tx in sorted(txs, key=lambda t: (t.date, t.id)):
        p = matcher.propose(tx, ledger, ctx)
        if p.lines and held & {f for f, _ in p.lines}:
            p.flags.append("depende_de_pendiente")
            p.reason += "; toca una factura con una propuesta pendiente (un pago depende del otro)"
        if any(ledger.inv[f].issued > tx.date for f, _ in p.lines):      # ISO dates compare as text
            p.flags.append("pago_anterior_a_factura")
            p.reason += "; el pago es anterior a la emision de la factura"
        p = (policy or apply_policy)(p, tx, cfg)
        if p.lines and p.tier not in ("amount_only",) and "ambiguo" not in p.flags and "cliente_ambiguo" not in p.flags:
            ledger.reserve([tuple(l) for l in p.lines])
            p.reserved = True
            if p.status == "pending":
                held |= {f for f, _ in p.lines}
        out.append(p)
    return out
