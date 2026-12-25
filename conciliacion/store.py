"""SQLite persistence: bank rows, invoices, proposals, the review actions and a hash-chained audit log.

Every state change goes through here, inside one transaction, and writes an audit row. The log is a
hash chain, so editing or deleting a past row is detectable by `verify_audit` (it is evidence of
tampering, not a way to prevent it: whoever owns the file can rebuild the chain).
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timezone

from . import journal
from .config import Config
from .models import BankTx, Invoice, Proposal

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices(folio INTEGER PRIMARY KEY, rut TEXT, name TEXT, issued TEXT, net INTEGER,
  iva INTEGER, total INTEGER, kind TEXT, ref_folio INTEGER);
CREATE TABLE IF NOT EXISTS bank_tx(id TEXT PRIMARY KEY, date TEXT, amount INTEGER, glosa TEXT);
CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY, tx_id TEXT UNIQUE, tier TEXT, confidence REAL,
  reason TEXT, residual INTEGER, flags TEXT, alternatives TEXT, status TEXT, hold TEXT, entry TEXT,
  reserved INTEGER, decided_by TEXT, decided_note TEXT);
CREATE TABLE IF NOT EXISTS proposal_lines(proposal_id TEXT, folio INTEGER, amount INTEGER);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, actor TEXT, action TEXT,
  proposal_id TEXT, detail TEXT, prev_hash TEXT, hash TEXT);
"""
ACTIVE = ("auto_posted", "approved", "pending")


class ReviewError(ValueError):
    """A review action that must be refused (fail closed)."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: str, clock=None):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.clock = clock or _now

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False

    # ---- audit ------------------------------------------------------------------------------
    def _audit(self, actor: str, action: str, pid: str | None, detail: dict):
        row = self.db.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row["hash"] if row else "GENESIS"
        at = self.clock()
        body = json.dumps({"at": at, "actor": actor, "action": action, "pid": pid, "detail": detail},
                          sort_keys=True, ensure_ascii=False)
        h = hashlib.sha256((prev + body).encode("utf-8")).hexdigest()
        self.db.execute("INSERT INTO audit(at, actor, action, proposal_id, detail, prev_hash, hash) VALUES(?,?,?,?,?,?,?)",
                        (at, actor, action, pid, json.dumps(detail, sort_keys=True, ensure_ascii=False), prev, h))

    def verify_audit(self) -> tuple:
        prev = "GENESIS"
        for r in self.db.execute("SELECT * FROM audit ORDER BY seq"):
            body = json.dumps({"at": r["at"], "actor": r["actor"], "action": r["action"], "pid": r["proposal_id"],
                               "detail": json.loads(r["detail"])}, sort_keys=True, ensure_ascii=False)
            if r["prev_hash"] != prev or hashlib.sha256((prev + body).encode("utf-8")).hexdigest() != r["hash"]:
                return False, r["seq"]
            prev = r["hash"]
        return True, None

    def audit_rows(self, limit: int = 20):
        return [dict(r) for r in self.db.execute("SELECT * FROM audit ORDER BY seq DESC LIMIT ?", (limit,))][::-1]

    # ---- data -------------------------------------------------------------------------------
    def load(self, invoices, txs):
        with self.db:
            for i in invoices:
                self.db.execute("INSERT OR IGNORE INTO invoices VALUES(?,?,?,?,?,?,?,?,?)",
                                (i.folio, i.rut, i.name, i.issued, i.net, i.iva, i.total, i.kind, i.ref_folio))
            for t in txs:
                self.db.execute("INSERT OR IGNORE INTO bank_tx VALUES(?,?,?,?)", (t.id, t.date, t.amount, t.glosa))

    def invoices(self):
        return [Invoice(r["folio"], r["rut"], r["name"], r["issued"], r["net"], r["iva"], r["total"], r["kind"],
                        r["ref_folio"]) for r in self.db.execute("SELECT * FROM invoices ORDER BY folio")]

    def new_txs(self):
        return [BankTx(r["id"], r["date"], r["amount"], r["glosa"]) for r in self.db.execute(
            "SELECT * FROM bank_tx WHERE id NOT IN (SELECT tx_id FROM proposals) ORDER BY date, id")]

    def applied(self, exclude: str | None = None) -> dict:
        q = ("SELECT folio, SUM(amount) a FROM proposal_lines l JOIN proposals p ON p.id = l.proposal_id "
             "WHERE p.reserved = 1 AND p.status IN ('auto_posted','approved','pending') AND p.id != ? GROUP BY folio")
        return {r["folio"]: r["a"] for r in self.db.execute(q, (exclude or "",))}

    def save(self, props, actor: str = "system"):
        with self.db:
            for p in props:
                self.db.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                                (p.id, p.tx_id, p.tier, p.confidence, p.reason, p.residual, json.dumps(p.flags),
                                 json.dumps(p.alternatives), p.status, json.dumps(p.hold),
                                 json.dumps(p.entry) if p.entry else None, 1 if p.reserved else 0))
                for folio, amt in p.lines:
                    self.db.execute("INSERT INTO proposal_lines VALUES(?,?,?)", (p.id, folio, amt))
                self._audit(actor, "auto_post" if p.status == "auto_posted" else "queued", p.id,
                            {"tier": p.tier, "confidence": p.confidence, "lines": p.lines, "hold": p.hold})

    def get(self, pid: str) -> Proposal:
        r = self.db.execute("SELECT * FROM proposals WHERE id = ?", (pid,)).fetchone()
        if not r:
            raise ReviewError(f"unknown proposal {pid}")
        lines = [[x["folio"], x["amount"]] for x in self.db.execute(
            "SELECT folio, amount FROM proposal_lines WHERE proposal_id = ?", (pid,))]
        return Proposal(r["id"], r["tx_id"], r["tier"], r["confidence"], r["reason"], lines, r["residual"],
                        json.loads(r["flags"]), json.loads(r["alternatives"]), r["status"], json.loads(r["hold"]),
                        json.loads(r["entry"]) if r["entry"] else None, bool(r["reserved"]))

    def list(self, status: str | None = None):
        q = "SELECT id FROM proposals" + (" WHERE status = ?" if status else "") + " ORDER BY id"
        return [self.get(r["id"]) for r in self.db.execute(q, (status,) if status else ())]

    def tx(self, tx_id: str) -> BankTx:
        r = self.db.execute("SELECT * FROM bank_tx WHERE id = ?", (tx_id,)).fetchone()
        return BankTx(r["id"], r["date"], r["amount"], r["glosa"])

    # ---- review -----------------------------------------------------------------------------
    def _pending(self, pid: str) -> Proposal:
        p = self.get(pid)
        if p.status != "pending":
            raise ReviewError(f"{pid} is {p.status}, only pending proposals can be reviewed")
        return p

    @staticmethod
    def _need_actor(actor: str, note: str):
        if not actor or not actor.strip():
            raise ReviewError("an actor is required")
        if not note or not note.strip():
            raise ReviewError("a note is required: say why")

    def _check_availability(self, pid: str, lines):
        used = self.applied(exclude=pid)
        for folio, amt in lines:
            r = self.db.execute("SELECT total, kind FROM invoices WHERE folio = ?", (folio,)).fetchone()
            if not r:
                raise ReviewError(f"folio {folio} does not exist")
            if r["kind"] not in ("factura", "nota_credito"):
                raise ReviewError(f"folio {folio} is {r['kind']} and cannot be settled")
            free = r["total"] - used.get(folio, 0)
            if (r["total"] >= 0 and not 0 < amt <= free) or (r["total"] < 0 and not free <= amt < 0):
                raise ReviewError(f"folio {folio}: cannot apply {amt}, only {free} is free")

    def approve(self, pid: str, actor: str, note: str):
        self._need_actor(actor, note)
        p = self._pending(pid)
        if not p.lines or p.entry is None:
            raise ReviewError(f"{pid} has no invoices to post: use reassign (or reject)")
        self._check_availability(pid, p.lines)
        journal.check_balanced(p.entry)
        with self.db:
            self.db.execute("UPDATE proposals SET status='approved', reserved=1, decided_by=?, decided_note=? WHERE id=?",
                            (actor, note, pid))
            self._audit(actor, "approve", pid, {"note": note, "lines": p.lines, "hold": p.hold})

    def reject(self, pid: str, actor: str, note: str):
        self._need_actor(actor, note)
        self._pending(pid)
        with self.db:
            self.db.execute("UPDATE proposals SET status='rejected', reserved=0, decided_by=?, decided_note=? WHERE id=?",
                            (actor, note, pid))
            self._audit(actor, "reject", pid, {"note": note})

    def reassign(self, pid: str, actor: str, note: str, lines, cfg: Config, accept_residual: bool = False):
        """The reviewer says which invoices the payment settles. The entry is rebuilt and re-validated."""
        self._need_actor(actor, note)
        p = self._pending(pid)
        tx = self.tx(p.tx_id)
        if tx.amount <= 0 or not lines:
            raise ReviewError("reassign needs a bank credit and at least one (folio, amount)")
        lines = [[int(f), int(a)] for f, a in lines]
        self._check_availability(pid, lines)
        entry = journal.settlement_entry(tx.amount, lines, cfg.rounding_max, memo=tx.glosa)
        if abs(entry["residual"]) > cfg.tol_abs and not accept_residual:
            raise ReviewError(f"residual {entry['residual']} exceeds tolerance {cfg.tol_abs}: "
                              "pass --accept-residual to post it to an account explicitly")
        with self.db:
            self.db.execute("DELETE FROM proposal_lines WHERE proposal_id = ?", (pid,))
            for f, a in lines:
                self.db.execute("INSERT INTO proposal_lines VALUES(?,?,?)", (pid, f, a))
            self.db.execute("UPDATE proposals SET status='approved', reserved=1, entry=?, residual=?, decided_by=?, "
                            "decided_note=? WHERE id=?", (json.dumps(entry), entry["residual"], actor, note, pid))
            self._audit(actor, "reassign", pid, {"note": note, "from": p.lines, "to": lines,
                                                 "residual": entry["residual"]})

    def unmatched(self):
        """Bank rows with no live proposal (rejected ones come back here)."""
        return [BankTx(r["id"], r["date"], r["amount"], r["glosa"]) for r in self.db.execute(
            "SELECT * FROM bank_tx WHERE id IN (SELECT tx_id FROM proposals WHERE status='rejected') ORDER BY date, id")]

    def counts(self) -> dict:
        return {r["status"]: r["n"] for r in self.db.execute("SELECT status, COUNT(*) n FROM proposals GROUP BY status")}
