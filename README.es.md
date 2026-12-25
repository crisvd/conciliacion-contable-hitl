# conciliacion-contable-hitl

Conciliación de la cartola bancaria contra facturas para una empresa chilena, **con una persona en el circuito**: reglas deterministas *proponen* cruces y asientos, una política pequeña decide qué puede contabilizarse solo, y todo lo demás cae en una cola de excepciones donde una persona aprueba, rechaza o reasigna, dejando rastro de auditoría.

Todo es **sintético, sin conexión, sin costo y solo con la biblioteca estándar** (Python 3.10+). Inglés completo en [README.md](README.md).

## Qué mide y por qué

Un asiento automático equivocado es caro (es silencioso y se propaga a los libros); una fila enviada a una persona cuesta unos minutos. Por eso la métrica principal es **cuántos asientos erróneos se contabilizan sin intervención humana**, y después cuánto trabajo se le quita a las personas.

| | dev (donde se ajustó) | held-out (se mide una vez) |
|---|---|---|
| filas de cartola | 308 | 297 |
| contabilizadas sin persona | 164 (53,2 %) | 179 (60,3 %) |
| **contabilizadas mal** | **0** | **0** |
| filas automatizables que salieron solas | 76,3 % | 83,6 % |
| precisión / cobertura de cruces | 94,2 % / 92,4 % | 97,2 % / 96,6 % |
| **línea base** (solo monto, contabiliza todo): malas / contabilizadas | 37 / 161 (23,0 %) | 39 / 166 (23,5 %) |

**Cómo leerlo:** los datos y el algoritmo tienen el mismo autor; el held-out sale del mismo generador con otra semilla; y «0 malas de 179» solo acota la tasa real a ~1,7 % (regla de tres) **sobre esta distribución sintética**, no sobre cartolas reales.

## Uso

```bash
python -m unittest discover -s tests -t .      # 69 pruebas
python -m conciliacion eval                    # puntajes dev, barrido del umbral, compuerta de CI
python -m conciliacion run                     # propone sobre data/dev en work/recon.db
python -m conciliacion review list             # la cola de excepciones
python -m conciliacion review approve P-T0010 --actor ana --note "revisé factura y cartola"
python -m conciliacion review reassign P-T0041 --actor ana --note "cliente confirma" --lines <folio>:<monto> <folio>:<monto>
python -m conciliacion panel                   # HTML estático en reports/panel.html
python -m conciliacion audit                   # verifica la cadena de hashes
```

`eval --split heldout` se corre **una sola vez** (guarda `reports/heldout.json`; una segunda corrida se rechaza).

## Cómo decide

Una fila se contabiliza sola solo si se cumplen **todas**: confianza ≥ 0,75 (nunca con una sola pieza de evidencia); monto ≤ 5.000.000 CLP; nivel permitido (no parcial, no «solo monto»); ninguna bandera bloqueante (ambiguo, duplicado, factura anulada, folio de otro cliente, pago en exceso, pago parcial, etc.); y un residuo dentro de tolerancia que va a una cuenta con nombre (5390 redondeo, 5301 gastos bancarios, 2101 anticipos). Los asientos **no pueden quedar descuadrados**: se verifica al construirlos, guardarlos y aprobarlos.

La persona que revisa necesita actor y una nota escrita, no puede aprobar dos veces ni aplicar una factura ya cubierta, y cada decisión queda en un registro encadenado por hash.

## Límites

Datos sintéticos; generador y algoritmo del mismo autor; reglas (un modelo de lenguaje no se midió); solo cuentas por cobrar, una cuenta y una moneda; SQLite y un solo usuario; la cadena de auditoría hace *detectable* la manipulación, no la impide; sin autenticación ni regla de cuatro ojos; búsqueda de combinaciones limitada a 5 facturas de las 18 más antiguas por cliente. No es asesoría contable ni legal.

Detalle en [docs/DECISIONS.md](docs/DECISIONS.md), [docs/risk-matrix.md](docs/risk-matrix.md) y [AI-USAGE.md](AI-USAGE.md).
