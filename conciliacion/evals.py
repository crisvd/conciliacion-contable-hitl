"""Scoring against ground truth: matches, automation, and above all *wrong automatic postings*."""
from __future__ import annotations

import json
import sys
from dataclasses import replace
from pathlib import Path

from .config import Config, load_config
from .engine import AmountOnlyMatcher, naive_policy, reconcile
from .generator import AUTOMATABLE_KINDS, ESCALATE_KINDS, NO_LINK_KINDS, load_dataset

ROOT = Path(__file__).resolve().parent.parent
HELDOUT_RESULT = ROOT / "reports" / "heldout.json"


def _primary_ok(p, t) -> bool:
    if t["kind"] in NO_LINK_KINDS:
        return not p.lines and p.tier != "bank_fee"
    if t["kind"] == "bank_fee":
        return p.tier == "bank_fee"
    return {f for f, _ in p.lines} == set(t["folios"])


def evaluate(invoices, txs, truth, cfg: Config, baseline: bool = False) -> dict:
    if baseline:
        props = reconcile(invoices, txs, cfg, matcher=AmountOnlyMatcher(cfg), policy=naive_policy)
    else:
        props = reconcile(invoices, txs, cfg)
    tmap = {t["tx"]: t for t in truth}
    by = {}
    pred, true_pairs, tp = set(), set(), 0
    auto_n = wrong = auto_correct = leak = 0
    pend_link = pend_helpful = 0
    wrong_ids = []
    for p in props:
        t = tmap[p.tx_id]
        k = by.setdefault(t["kind"], {"n": 0, "auto": 0, "auto_correct": 0, "pending": 0})
        k["n"] += 1
        ok = _primary_ok(p, t)
        for f, _ in p.lines:
            pred.add((p.tx_id, f))
        if t["kind"] not in NO_LINK_KINDS and t["kind"] != "bank_fee":
            for f in t["folios"]:
                true_pairs.add((p.tx_id, f))
        if p.status == "auto_posted":
            auto_n += 1
            k["auto"] += 1
            if ok:
                auto_correct += 1
                k["auto_correct"] += 1
            else:
                wrong += 1
                wrong_ids.append({"tx": p.tx_id, "kind": t["kind"], "tier": p.tier, "conf": p.confidence,
                                  "proposed": p.lines, "truth": t["folios"]})
            if t["kind"] in ESCALATE_KINDS:
                leak += 1
        else:
            k["pending"] += 1
            if t["kind"] not in NO_LINK_KINDS and t["kind"] != "bank_fee":
                pend_link += 1
                cands = [{f for f, _ in p.lines}] + [set(a) for a in p.alternatives]
                if set(t["folios"]) in cands:
                    pend_helpful += 1
    tp = len(pred & true_pairs)
    automatable = sum(1 for t in truth if t["kind"] in AUTOMATABLE_KINDS)
    n = len(props)
    return {
        "n_bank_rows": n,
        "auto_posted": auto_n,
        "auto_rate": round(auto_n / n, 4),
        "wrong_auto": wrong,
        "wrong_auto_rate_of_auto": round(wrong / auto_n, 4) if auto_n else 0.0,
        "wrong_auto_rate_of_rows": round(wrong / n, 4),
        "escalate_kinds_auto_posted": leak,
        "automatable_rows": automatable,
        "automation_recall": round(auto_correct / automatable, 4) if automatable else 0.0,
        "link_precision": round(tp / len(pred), 4) if pred else 0.0,
        "link_recall": round(tp / len(true_pairs), 4) if true_pairs else 0.0,
        "pending_with_link_truth": pend_link,
        "pending_truth_in_top3": pend_helpful,
        "pending_helpful_rate": round(pend_helpful / pend_link, 4) if pend_link else 0.0,
        "by_kind": dict(sorted(by.items())),
        "wrong_auto_detail": wrong_ids,
    }


def sweep(invoices, txs, truth, cfg: Config, thresholds=(0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95, 0.99)):
    rows = []
    for th in thresholds:
        m = evaluate(invoices, txs, truth, replace(cfg, auto_threshold=th))
        rows.append({"threshold": th, "auto_rate": m["auto_rate"], "wrong_auto": m["wrong_auto"],
                     "automation_recall": m["automation_recall"]})
    return rows


def render(m: dict, title: str) -> str:
    L = [f"## {title}", "", "| metric | value |", "|---|---|"]
    for k in ("n_bank_rows", "auto_posted", "auto_rate", "wrong_auto", "wrong_auto_rate_of_auto",
              "wrong_auto_rate_of_rows", "escalate_kinds_auto_posted", "automatable_rows", "automation_recall",
              "link_precision", "link_recall", "pending_with_link_truth", "pending_truth_in_top3",
              "pending_helpful_rate"):
        L.append(f"| {k} | {m[k]} |")
    L += ["", "| kind | rows | auto | auto correct | pending |", "|---|---|---|---|---|"]
    for k, v in m["by_kind"].items():
        L.append(f"| {k} | {v['n']} | {v['auto']} | {v['auto_correct']} | {v['pending']} |")
    return "\n".join(L) + "\n"


def run_dev(cfg_path=None, data=None) -> dict:
    cfg = load_config(cfg_path or str(ROOT / "config" / "policy.json"))
    invs, txs, truth = load_dataset(data or str(ROOT / "data" / "dev"))
    return {"rules": evaluate(invs, txs, truth, cfg), "baseline": evaluate(invs, txs, truth, cfg, baseline=True),
            "sweep": sweep(invs, txs, truth, cfg)}


# Quality gates for CI (dev split). Set after looking at the dev numbers: they guard against regressions,
# they are not a claim about real data.
GATES = {"wrong_auto_max": 0, "automation_recall_min": 0.70, "link_recall_min": 0.85}


def gate(m: dict) -> list:
    bad = []
    if m["wrong_auto"] > GATES["wrong_auto_max"]:
        bad.append(f"wrong_auto {m['wrong_auto']} > {GATES['wrong_auto_max']}")
    if m["automation_recall"] < GATES["automation_recall_min"]:
        bad.append(f"automation_recall {m['automation_recall']} < {GATES['automation_recall_min']}")
    if m["link_recall"] < GATES["link_recall_min"]:
        bad.append(f"link_recall {m['link_recall']} < {GATES['link_recall_min']}")
    return bad


def main(argv=None) -> int:
    res = run_dev()
    print(render(res["rules"], "rules + policy (dev)"))
    print(render(res["baseline"], "baseline: amount-only, auto-post everything (dev)"))
    print("| threshold | auto_rate | wrong_auto | automation_recall |\n|---|---|---|---|")
    for r in res["sweep"]:
        print(f"| {r['threshold']} | {r['auto_rate']} | {r['wrong_auto']} | {r['automation_recall']} |")
    bad = gate(res["rules"])
    for b in bad:
        print("GATE FAILED:", b, file=sys.stderr)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
