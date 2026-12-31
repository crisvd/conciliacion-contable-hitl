from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import evals
from .config import load_config
from .engine import reconcile
from .generator import load_dataset, write_dataset
from .panel import render as render_panel
from .store import ReviewError, Store

ROOT = Path(__file__).resolve().parent.parent
SEEDS = {"dev": 11, "heldout": 2027}


def _cfg(a):
    return load_config(a.config or str(ROOT / "config" / "policy.json"))


def cmd_generate(a):
    for split, seed in SEEDS.items():
        info = write_dataset(seed, str(ROOT / "data" / split))
        print(split, seed, info)
    return 0


def cmd_run(a):
    cfg = _cfg(a)
    invs, txs, _ = load_dataset(a.data)
    Path(a.db).parent.mkdir(parents=True, exist_ok=True)
    with Store(a.db) as st:
        st.load(invs, txs)
        todo = st.new_txs()
        props = reconcile(st.invoices(), todo, cfg, applied=st.applied())
        st.save(props)
        print(f"{len(todo)} new bank rows -> {st.counts()}")
    return 0


def cmd_review(a):
    with Store(a.db) as st:
        return _review(a, st)


def _review(a, st):
    try:
        if a.action == "list":
            for p in st.list("pending"):
                tx = st.tx(p.tx_id)
                print(f"{p.id}  {tx.date}  {tx.amount:>12}  {p.tier:<15} {p.confidence:<5} {','.join(p.flags) or '-':<30} {tx.glosa}")
        elif a.action == "show":
            p = st.get(a.pid)
            print(json.dumps({**p.to_dict(), "tx": st.tx(p.tx_id).__dict__}, indent=1, ensure_ascii=False))
        elif a.action == "approve":
            st.approve(a.pid, a.actor, a.note)
            print("approved", a.pid)
        elif a.action == "reject":
            st.reject(a.pid, a.actor, a.note)
            print("rejected", a.pid)
        elif a.action == "reassign":
            try:
                lines = [(int(folio), int(amount)) for folio, amount in (x.split(":") for x in a.lines)]
            except ValueError:
                raise ReviewError("--lines must be folio:amount pairs of integers, e.g. 1001:595000") from None
            st.reassign(a.pid, a.actor, a.note, lines, _cfg(a), accept_residual=a.accept_residual)
            print("reassigned and approved", a.pid)
    except ReviewError as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return 2
    return 0


def cmd_panel(a):
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with Store(a.db) as st:
        Path(a.out).write_text(render_panel(st), encoding="utf-8")
    print("wrote", a.out)
    return 0


def cmd_audit(a):
    with Store(a.db) as st:
        ok, bad = st.verify_audit()
    print("audit chain intact" if ok else f"audit chain BROKEN at row {bad}")
    return 0 if ok else 1


def cmd_eval(a):
    cfg = _cfg(a)
    if a.split == "dev":
        return evals.main()
    if evals.HELDOUT_RESULT.exists():
        print(f"REFUSED: {evals.HELDOUT_RESULT} already exists. The held-out split is scored once; "
              "re-running it after tuning would make it a second dev set.", file=sys.stderr)
        return 2
    invs, txs, truth = load_dataset(str(ROOT / "data" / "heldout"))
    res = {"config": cfg.to_dict(), "rules": evals.evaluate(invs, txs, truth, cfg),
           "baseline": evals.evaluate(invs, txs, truth, cfg, baseline=True)}
    evals.HELDOUT_RESULT.parent.mkdir(exist_ok=True)
    evals.HELDOUT_RESULT.write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    md = evals.render(res["rules"], "rules + policy (held-out)") + "\n" + evals.render(res["baseline"], "baseline (held-out)")
    (evals.HELDOUT_RESULT.parent / "heldout.md").write_text(md, encoding="utf-8")
    print(md)
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="conciliacion")
    ap.add_argument("--config", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("generate").set_defaults(fn=cmd_generate)
    r = sub.add_parser("run")
    r.add_argument("--data", default=str(ROOT / "data" / "dev"))
    r.add_argument("--db", default=str(ROOT / "work" / "recon.db"))
    r.set_defaults(fn=cmd_run)
    rv = sub.add_parser("review")
    rv.add_argument("action", choices=["list", "show", "approve", "reject", "reassign"])
    rv.add_argument("pid", nargs="?")
    rv.add_argument("--db", default=str(ROOT / "work" / "recon.db"))
    rv.add_argument("--actor", default="")
    rv.add_argument("--note", default="")
    rv.add_argument("--lines", nargs="*", default=[], help="folio:amount ...")
    rv.add_argument("--accept-residual", action="store_true")
    rv.set_defaults(fn=cmd_review)
    pn = sub.add_parser("panel")
    pn.add_argument("--db", default=str(ROOT / "work" / "recon.db"))
    pn.add_argument("--out", default=str(ROOT / "reports" / "panel.html"))
    pn.set_defaults(fn=cmd_panel)
    au = sub.add_parser("audit")
    au.add_argument("--db", default=str(ROOT / "work" / "recon.db"))
    au.set_defaults(fn=cmd_audit)
    ev = sub.add_parser("eval")
    ev.add_argument("--split", choices=["dev", "heldout"], default="dev")
    ev.set_defaults(fn=cmd_eval)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
