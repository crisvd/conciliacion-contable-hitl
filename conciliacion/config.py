"""Policy configuration. Fails closed: unknown keys or nonsense values refuse to load."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields


@dataclass(frozen=True)
class Config:
    auto_threshold: float = 0.75      # confidence needed to post without a human
    auto_limit: int = 5_000_000       # CLP: above this a human always decides
    tol_abs: int = 500                # CLP: max shortfall accepted as fee/rounding with folio evidence
    rounding_max: int = 5             # CLP: residual up to this is "diferencia de redondeo"
    subset_max: int = 5               # max invoices explained by one payment
    subset_pool: int = 18             # oldest open items of a customer considered for subsets
    name_min_prefix: int = 12         # chars of a customer name that must appear in the glosa
    name_strong: float = 0.80
    name_weak: float = 0.60
    name_margin: float = 0.20         # strong name needs this lead over the runner-up
    bank_fee_max: int = 20_000        # CLP: known bank charges up to this may post alone
    bank_fee_patterns: tuple = ("COMISION", "IMPUESTO LEY", "IVA COMISION", "MANTENCION")

    def validate(self) -> "Config":
        if not 0.0 < self.auto_threshold <= 1.0:
            raise ValueError("auto_threshold must be in (0, 1]")
        for name in ("auto_limit", "tol_abs", "rounding_max", "bank_fee_max"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must be >= 0")
        if self.rounding_max > self.tol_abs:
            raise ValueError("rounding_max cannot exceed tol_abs")
        if not 1 <= self.subset_max <= 8 or not 1 <= self.subset_pool <= 24:
            raise ValueError("subset_max in 1..8 and subset_pool in 1..24 (combinatorial cost)")
        if not 0 < self.name_weak <= self.name_strong <= 1:
            raise ValueError("need 0 < name_weak <= name_strong <= 1")
        return self

    def to_dict(self) -> dict:
        return asdict(self)


def load_config(path: str | None) -> Config:
    if not path:
        return Config().validate()
    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)
    known = {f.name for f in fields(Config)}
    unknown = set(raw) - known
    if unknown:
        raise ValueError(f"unknown config keys: {sorted(unknown)}")
    if "bank_fee_patterns" in raw:
        raw["bank_fee_patterns"] = tuple(raw["bank_fee_patterns"])
    return Config(**raw).validate()
