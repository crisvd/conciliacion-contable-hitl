from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

PAYABLE_KINDS = ("factura", "nota_credito")


@dataclass(frozen=True)
class Invoice:
    folio: int
    rut: str
    name: str
    issued: str          # ISO date
    net: int             # CLP, integers only: money is never a float
    iva: int
    total: int           # negative for a credit note
    kind: str = "factura"        # factura | nota_credito | anulada
    ref_folio: Optional[int] = None

    @property
    def payable(self) -> bool:
        return self.kind in PAYABLE_KINDS


@dataclass(frozen=True)
class BankTx:
    id: str
    date: str
    amount: int          # CLP; > 0 = abono, < 0 = cargo
    glosa: str


@dataclass
class Proposal:
    id: str
    tx_id: str
    tier: str
    confidence: float
    reason: str
    lines: list = field(default_factory=list)          # [[folio, applied_amount], ...]
    residual: int = 0                                  # invoices applied - bank amount
    flags: list = field(default_factory=list)
    alternatives: list = field(default_factory=list)   # [[folio, ...], ...]
    status: str = "pending"                            # auto_posted | pending | approved | rejected
    hold: list = field(default_factory=list)           # why a human is needed
    entry: Optional[dict] = None
    reserved: bool = False                             # its lines hold invoice balance while it waits

    def to_dict(self) -> dict:
        return asdict(self)
