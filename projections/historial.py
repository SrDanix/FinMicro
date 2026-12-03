"""Historial mensual para la proyección (RF-34) y el flujo de caja (RF-16)."""
from dateutil.relativedelta import relativedelta
from django.db.models import Sum
from django.utils import timezone

from finances.models import Categoria, Movimiento

from .services import proyectar_ingresos


def historial_ingresos_mensuales(usuario, meses=6, mes_referencia=None, tipo=Categoria.Tipo.INGRESO):
    """Totales mensuales de los meses completos previos a `mes_referencia`.

    Incluye los meses sin movimientos como 0, porque la regresión necesita
    una serie continua. El mes en curso se excluye por estar incompleto.
    """
    mes_referencia = (mes_referencia or timezone.localdate()).replace(day=1)
    meses_ref, valores = [], []
    for i in range(meses, 0, -1):
        mes_ref = mes_referencia - relativedelta(months=i)
        total = Movimiento.objects.filter(
            usuario=usuario,
            tipo=tipo,
            fecha__year=mes_ref.year,
            fecha__month=mes_ref.month,
        ).aggregate(t=Sum("monto"))["t"] or 0
        meses_ref.append(mes_ref)
        valores.append(total)
    return meses_ref, valores


def recortar_inicio(historial):
    """Quita los meses en 0 previos al primer ingreso (RN-12).

    Devuelve None si hay menos de dos meses con ingresos.
    """
    if sum(1 for v in historial if v > 0) < 2:
        return None
    inicio = next(i for i, v in enumerate(historial) if v > 0)
    return historial[inicio:]


def ingreso_proyectado(usuario, mes):
    """Ingreso proyectado para `mes` con los datos previos; None sin historial suficiente."""
    _, historial = historial_ingresos_mensuales(usuario, meses=6, mes_referencia=mes)
    serie = recortar_inicio(historial)
    if serie is None:
        return None
    return proyectar_ingresos(serie, meses_futuros=1)[0]
