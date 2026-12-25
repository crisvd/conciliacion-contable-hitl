from conciliacion.config import Config
from conciliacion.models import BankTx, Invoice
from conciliacion.rut import make_rut

RUT_A = make_rut(76123456)
RUT_B = make_rut(77234567)
NAME_A = "COMERCIAL LOS ANDES SPA"
NAME_B = "FERRETERIA EL ROBLE LTDA"


def inv(folio, total, rut=RUT_A, name=NAME_A, kind="factura", ref=None, issued="2026-01-05"):
    net = round(total / 1.19)
    return Invoice(folio, rut, name, issued, net, total - net, total, kind, ref)


def tx(n, amount, glosa, date="2026-02-01"):
    return BankTx(f"T{n:04d}", date, amount, glosa)


CFG = Config().validate()
