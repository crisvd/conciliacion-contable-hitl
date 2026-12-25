"""Static HTML exception panel (no JavaScript, no server): what a reviewer needs to decide."""
from __future__ import annotations

from html import escape

from .store import Store

CSS = ("body{font:14px system-ui,sans-serif;margin:24px;color:#1b1f23}table{border-collapse:collapse;width:100%}"
       "th,td{border:1px solid #d0d7de;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f6f8fa}"
       ".flag{background:#fff1cc;border-radius:4px;padding:1px 6px;margin-right:4px;display:inline-block}"
       ".low{color:#b42318}.ok{color:#067647}code{background:#f6f8fa;padding:1px 4px}h2{margin-top:28px}")


def _clp(n: int) -> str:
    return f"${n:,}".replace(",", ".")


def render(store: Store) -> str:
    pend = store.list("pending")
    counts = store.counts()
    rows = []
    for p in pend:
        tx = store.tx(p.tx_id)
        lines = "<br>".join(f"folio {f}: {_clp(a)}" for f, a in p.lines) or "<i>sin candidato</i>"
        alts = "<br>".join("o: " + ", ".join(map(str, a)) for a in p.alternatives)
        flags = "".join(f'<span class="flag">{escape(f)}</span>' for f in p.flags)
        hold = "<br>".join(escape(h) for h in p.hold)
        cls = "ok" if p.confidence >= 0.7 else "low"
        cmd = (f"python -m conciliacion review approve {p.id} --actor NOMBRE --note \"...\"<br>"
               f"python -m conciliacion review reject {p.id} --actor NOMBRE --note \"...\"")
        rows.append(f"<tr><td><b>{escape(p.id)}</b><br>{escape(tx.date)}</td><td>{_clp(tx.amount)}</td>"
                    f"<td>{escape(tx.glosa)}</td><td>{escape(p.tier)}<br><span class=\"{cls}\">{p.confidence}</span></td>"
                    f"<td>{lines}<br>{alts}<br><small>residuo {p.residual}</small></td><td>{flags}</td>"
                    f"<td>{escape(p.reason)}<br><small>{hold}</small></td><td><code>{cmd}</code></td></tr>")
    audit = "".join(f"<tr><td>{r['seq']}</td><td>{escape(r['at'])}</td><td>{escape(r['actor'])}</td>"
                    f"<td>{escape(r['action'])}</td><td>{escape(r['proposal_id'] or '')}</td></tr>"
                    for r in store.audit_rows(15))
    ok, bad = store.verify_audit()
    chain = "intacta" if ok else f"ROTA en la fila {bad}"
    summary = ", ".join(f"{k}: {v}" for k, v in sorted(counts.items()))
    return (f"<!doctype html><html lang=\"es\"><meta charset=\"utf-8\"><title>Cola de excepciones</title>"
            f"<style>{CSS}</style><h1>Cola de excepciones</h1><p>{escape(summary)}. Cadena de auditoria: <b>{chain}</b>.</p>"
            f"<p>Esta pagina es solo lectura: las decisiones se toman con la linea de comandos y quedan en la auditoria.</p>"
            f"<h2>Pendientes ({len(pend)})</h2><table><tr><th>Propuesta</th><th>Monto</th><th>Glosa</th><th>Nivel / confianza</th>"
            f"<th>Facturas propuestas</th><th>Banderas</th><th>Por que espera a una persona</th><th>Decidir</th></tr>"
            f"{''.join(rows)}</table><h2>Ultimos eventos de auditoria</h2><table><tr><th>#</th><th>Cuando</th><th>Quien</th>"
            f"<th>Accion</th><th>Propuesta</th></tr>{audit}</table></html>")
