"""Proyección de ingresos, escenarios y evaluación de inversiones (VAN, TIR, payback).

Los cálculos intermedios usan float por ser estimaciones; el resultado
final se devuelve en Decimal redondeado al peso.
"""
from decimal import ROUND_HALF_UP, Decimal


def _redondear_clp(monto: float) -> Decimal:
    return Decimal(str(monto)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)


def regresion_lineal_simple(valores_y: list[float]) -> tuple[float, float]:
    """Mínimos cuadrados de y = a + b·x con x = 0, 1, 2, ..."""
    n = len(valores_y)
    if n < 2:
        raise ValueError("Se necesitan al menos 2 meses de historial para proyectar.")

    xs = list(range(n))
    suma_x = sum(xs)
    suma_y = sum(valores_y)
    suma_xy = sum(x * y for x, y in zip(xs, valores_y, strict=True))
    suma_x2 = sum(x * x for x in xs)

    denominador = n * suma_x2 - suma_x**2
    if denominador == 0:
        b = 0.0
    else:
        b = (n * suma_xy - suma_x * suma_y) / denominador
    a = (suma_y - b * suma_x) / n
    return a, b


def proyectar_ingresos(historial_mensual: list[Decimal], meses_futuros: int = 3) -> list[Decimal]:
    """Proyección por tendencia lineal, acotada en 0."""
    valores = [float(v) for v in historial_mensual]
    a, b = regresion_lineal_simple(valores)
    n = len(valores)

    proyeccion = []
    for i in range(meses_futuros):
        x = n + i
        valor = max(0.0, a + b * x)
        proyeccion.append(_redondear_clp(valor))
    return proyeccion


def calcular_van(tasa_descuento: float, flujos: list[float]) -> float:
    """flujos[0] es la inversión inicial (negativa)."""
    return sum(flujo / (1 + tasa_descuento) ** i for i, flujo in enumerate(flujos))


def calcular_tir(flujos: list[float], tolerancia=1e-6, iteraciones_max=200):
    """TIR por bisección entre -99 % y 1000 %; None si el VAN no cambia de signo.

    Bisección en lugar de Newton-Raphson: siempre converge y no necesita
    una estimación inicial.
    """
    baja, alta = -0.99, 10.0
    van_baja = calcular_van(baja, flujos)
    van_alta = calcular_van(alta, flujos)

    if van_baja == 0:
        return baja
    if van_alta == 0:
        return alta
    if van_baja * van_alta > 0:
        return None

    for _ in range(iteraciones_max):
        medio = (baja + alta) / 2
        van_medio = calcular_van(medio, flujos)
        if abs(van_medio) < tolerancia:
            return medio
        if van_baja * van_medio < 0:
            alta = medio
        else:
            baja = medio
            van_baja = van_medio
    return (baja + alta) / 2


def calcular_payback(flujos: list[float]):
    """Períodos (con fracción) hasta recuperar la inversión; None si no se recupera."""
    acumulado = flujos[0]
    if acumulado >= 0:
        return 0.0

    for i, flujo in enumerate(flujos[1:], start=1):
        acumulado_anterior = acumulado
        acumulado += flujo
        if acumulado >= 0:
            fraccion = (-acumulado_anterior / flujo) if flujo else 0.0
            return (i - 1) + fraccion
    return None


def evaluar_viabilidad(inversion_inicial: Decimal, flujos_periodo: list[Decimal], tasa_descuento: Decimal) -> dict:
    """VAN, TIR, payback y relación beneficio/costo de una inversión (RF-35)."""
    flujos = [-abs(float(inversion_inicial))] + [float(f) for f in flujos_periodo]
    tasa = float(tasa_descuento)

    van = calcular_van(tasa, flujos)
    tir = calcular_tir(flujos)
    payback = calcular_payback(flujos)

    van_ingresos = sum(f / (1 + tasa) ** i for i, f in enumerate(flujos) if i > 0 and f > 0)
    van_egresos = abs(flujos[0]) + sum(
        abs(f) / (1 + tasa) ** i for i, f in enumerate(flujos) if i > 0 and f < 0
    )
    beneficio_costo = (van_ingresos / van_egresos) if van_egresos else None

    return {
        "van": _redondear_clp(van),
        "tir_porcentaje": round(tir * 100, 2) if tir is not None else None,
        "payback_periodos": round(payback, 2) if payback is not None else None,
        "beneficio_costo": round(beneficio_costo, 2) if beneficio_costo else None,
        "viable": van > 0,
        "tasa_descuento_porcentaje": round(tasa * 100, 2),
    }

# Escenarios (RF-36)

ESCENARIOS = (
    # nombre, variación de ingresos, variación de gastos
    ("Optimista", Decimal("0.10"), Decimal("-0.05")),
    ("Base", Decimal("0"), Decimal("0")),
    ("Pesimista", Decimal("-0.15"), Decimal("0.05")),
)


def proyectar_escenarios(ingresos_base, gastos_base, escenarios=ESCENARIOS):
    """Aplica a la proyección base los supuestos de cada escenario."""
    if len(ingresos_base) != len(gastos_base):
        raise ValueError("Ingresos y gastos deben cubrir los mismos meses.")
    salida = []
    for nombre, var_ingresos, var_gastos in escenarios:
        meses, acumulado = [], Decimal("0")
        for ingreso, gasto in zip(ingresos_base, gastos_base, strict=True):
            ingresos = _redondear_clp(Decimal(ingreso) * (1 + var_ingresos))
            gastos = _redondear_clp(Decimal(gasto) * (1 + var_gastos))
            acumulado += ingresos - gastos
            meses.append({"ingresos": ingresos, "gastos": gastos, "resultado": ingresos - gastos, "acumulado": acumulado})
        salida.append({
            "nombre": nombre,
            "variacion_ingresos": int(var_ingresos * 100),
            "variacion_gastos": int(var_gastos * 100),
            "meses": meses,
            "acumulado": acumulado,
        })
    return salida
