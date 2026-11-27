"""Planes, pasarelas de pago (Khipu y Flow), confirmación de pagos y renovación.

Las pasarelas comparten la interfaz `PasarelaPago`; las vistas solo usan
`obtener_pasarela`. Sin credenciales (PAGOS_MODO_SIMULADO) el pago se
completa en una pantalla interna de prueba.
"""
import hashlib
import hmac
import logging
import uuid
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode

import requests
from dateutil.relativedelta import relativedelta
from django.conf import settings
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .models import Plan, Suscripcion

logger = logging.getLogger(__name__)

# Premium mensual con aviso previo y días de gracia (RF-28, RN-28).
DURACION_PERIODO = relativedelta(months=1)
DIAS_AVISO_VENCIMIENTO = 3
DIAS_GRACIA = 3


def asegurar_plan_basico(usuario):
    """Suscribe al usuario al Plan Básico si no tiene plan activo (RN-03)."""
    plan_basico, _ = Plan.objects.get_or_create(
        codigo=Plan.Codigo.BASICO,
        defaults={
            "nombre": "Plan Básico",
            "precio_mensual_clp": 0,
            "con_publicidad": True,
            "limite_movimientos_mensuales": 60,
            "incluye_proyecciones": True,
            "incluye_evaluador_viabilidad": False,
            "descripcion": "Gratis, financiado con publicidad. Gestión financiera e "
            "impuestos incluidos, con tope de 60 movimientos al mes.",
        },
    )
    if not usuario.suscripcion_activa:
        Suscripcion.objects.create(
            usuario=usuario,
            plan=plan_basico,
            estado=Suscripcion.Estado.ACTIVA,
            metodo_pago=Suscripcion.MetodoPago.NINGUNO,
        )
    return plan_basico


def asegurar_plan_premium():
    plan_premium, _ = Plan.objects.get_or_create(
        codigo=Plan.Codigo.PREMIUM,
        defaults={
            "nombre": "Plan Premium",
            "precio_mensual_clp": 9990,
            "con_publicidad": False,
            "limite_movimientos_mensuales": None,
            "incluye_proyecciones": True,
            "incluye_evaluador_viabilidad": True,
            "descripcion": "Sin publicidad, movimientos ilimitados y evaluador de "
            "viabilidad (VAN/TIR/Payback) para tu propio negocio.",
        },
    )
    return plan_premium


@dataclass(frozen=True)
class EstadoPago:
    """Estado del pago informado por la pasarela al consultarla."""

    pagado: bool
    monto: int
    orden: str


class ErrorPasarela(RuntimeError):
    pass


class PasarelaPago:
    """Interfaz común: iniciar_pago y consultar_estado."""

    nombre = "base"

    def iniciar_pago(self, request, suscripcion: Suscripcion) -> str:
        """URL de pago a la que se redirige al usuario."""
        raise NotImplementedError

    def consultar_estado(self, referencia: str) -> EstadoPago:
        """Estado real del pago consultado a la pasarela (RF-27)."""
        raise NotImplementedError

    def _modo_simulado(self) -> bool:
        return getattr(settings, "PAGOS_MODO_SIMULADO", True)


class KhipuGateway(PasarelaPago):
    """Khipu API v3 (https://docs.khipu.com/apis/v3/instant-payments).

    Verificar el contrato vigente antes de operar en producción.
    """

    nombre = "khipu"
    API_URL = "https://payment-api.khipu.com/v3/payments"

    def iniciar_pago(self, request, suscripcion: Suscripcion) -> str:
        api_key = getattr(settings, "KHIPU_API_KEY", "")
        transaction_id = f"finmicro-{suscripcion.id}-{uuid.uuid4().hex[:8]}"

        if self._modo_simulado() or not api_key:
            suscripcion.referencia_pago = transaction_id
            suscripcion.metodo_pago = Suscripcion.MetodoPago.KHIPU
            suscripcion.save(update_fields=["referencia_pago", "metodo_pago"])
            return request.build_absolute_uri(
                reverse("subscriptions:pago_simulado", args=[suscripcion.id])
            )

        payload = {
            "subject": f"FinMicro — {suscripcion.plan.nombre}",
            "amount": suscripcion.plan.precio_mensual_clp,
            "currency": "CLP",
            "transaction_id": transaction_id,
            "return_url": request.build_absolute_uri(reverse("subscriptions:mi_suscripcion")),
            "cancel_url": request.build_absolute_uri(reverse("subscriptions:planes")),
            "notify_url": request.build_absolute_uri(reverse("subscriptions:webhook_khipu")),
        }
        respuesta = requests.post(
            self.API_URL,
            json=payload,
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            timeout=10,
        )
        respuesta.raise_for_status()
        datos = respuesta.json()

        suscripcion.referencia_pago = datos["payment_id"]
        suscripcion.metodo_pago = Suscripcion.MetodoPago.KHIPU
        suscripcion.save(update_fields=["referencia_pago", "metodo_pago"])
        return datos["payment_url"]

    def consultar_estado(self, referencia: str) -> EstadoPago:
        api_key = getattr(settings, "KHIPU_API_KEY", "")
        if self._modo_simulado() or not api_key:
            raise ErrorPasarela("Khipu no está configurado (modo simulado).")
        try:
            respuesta = requests.get(f"{self.API_URL}/{referencia}", headers={"x-api-key": api_key}, timeout=10)
            respuesta.raise_for_status()
            datos = respuesta.json()
            return EstadoPago(datos.get("status") == "done", int(float(datos["amount"])), str(datos["transaction_id"]))
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            raise ErrorPasarela(f"No se pudo consultar el pago en Khipu: {error}") from error


class FlowGateway(PasarelaPago):
    """Flow.cl (https://www.flow.cl/docs/api.html).

    Cada petición se firma con HMAC-SHA256 sobre los parámetros ordenados
    por nombre; la firma va en el parámetro `s`.
    """

    nombre = "flow"

    def _api_url(self) -> str:
        return getattr(settings, "FLOW_API_URL", "https://sandbox.flow.cl/api")

    def _firmar(self, params: dict, secret_key: str) -> str:
        params_ordenados = sorted(params.items())
        cadena = "".join(f"{clave}{valor}" for clave, valor in params_ordenados)
        return hmac.new(secret_key.encode(), cadena.encode(), hashlib.sha256).hexdigest()

    def iniciar_pago(self, request, suscripcion: Suscripcion) -> str:
        api_key = getattr(settings, "FLOW_API_KEY", "")
        secret_key = getattr(settings, "FLOW_SECRET_KEY", "")
        commerce_order = f"finmicro-{suscripcion.id}-{uuid.uuid4().hex[:8]}"

        if self._modo_simulado() or not api_key or not secret_key:
            suscripcion.referencia_pago = commerce_order
            suscripcion.metodo_pago = Suscripcion.MetodoPago.FLOW
            suscripcion.save(update_fields=["referencia_pago", "metodo_pago"])
            return request.build_absolute_uri(
                reverse("subscriptions:pago_simulado", args=[suscripcion.id])
            )

        params = {
            "apiKey": api_key,
            "commerceOrder": commerce_order,
            "subject": f"FinMicro — {suscripcion.plan.nombre}",
            "currency": "CLP",
            "amount": suscripcion.plan.precio_mensual_clp,
            "email": suscripcion.usuario.email,
            "urlConfirmation": request.build_absolute_uri(
                reverse("subscriptions:webhook_flow")
            ),
            # Flow vuelve con POST: la vista de retorno no usa CSRF y solo redirige.
            "urlReturn": request.build_absolute_uri(reverse("subscriptions:retorno_pago")),
        }
        params["s"] = self._firmar(params, secret_key)

        respuesta = requests.post(
            f"{self._api_url()}/payment/create",
            data=urlencode(params),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=10,
        )
        respuesta.raise_for_status()
        datos = respuesta.json()

        suscripcion.referencia_pago = datos["token"]
        suscripcion.metodo_pago = Suscripcion.MetodoPago.FLOW
        suscripcion.save(update_fields=["referencia_pago", "metodo_pago"])
        return f"{datos['url']}?token={datos['token']}"

    def consultar_estado(self, referencia: str) -> EstadoPago:
        """payment/getStatus. Estado 2 = pagada."""
        api_key = getattr(settings, "FLOW_API_KEY", "")
        secret_key = getattr(settings, "FLOW_SECRET_KEY", "")
        if self._modo_simulado() or not api_key or not secret_key:
            raise ErrorPasarela("Flow no está configurado (modo simulado).")
        params = {"apiKey": api_key, "token": referencia}
        params["s"] = self._firmar(params, secret_key)
        try:
            respuesta = requests.get(f"{self._api_url()}/payment/getStatus", params=params, timeout=10)
            respuesta.raise_for_status()
            datos = respuesta.json()
            return EstadoPago(int(datos["status"]) == 2, int(float(datos["amount"])), str(datos["commerceOrder"]))
        except (requests.RequestException, ValueError, KeyError, TypeError) as error:
            raise ErrorPasarela(f"No se pudo consultar el pago en Flow: {error}") from error


def obtener_pasarela(nombre: str) -> PasarelaPago:
    pasarelas = {"khipu": KhipuGateway, "flow": FlowGateway}
    clase = pasarelas.get(nombre)
    if not clase:
        raise ValueError(f"Pasarela de pago desconocida: {nombre}")
    return clase()

# Confirmación de pagos (RF-27)

def procesar_notificacion(nombre_pasarela: str, referencia: str) -> Suscripcion | None:
    """Procesa el aviso de una pasarela de forma idempotente (RN-27).

    Activa el plan solo si la pasarela confirma el pago y coinciden la orden
    y el monto. Lanza ErrorPasarela si no se puede consultar.
    """
    suscripcion = (
        Suscripcion.objects.select_related("plan", "usuario")
        .filter(referencia_pago=referencia, metodo_pago=nombre_pasarela)
        .first()
    )
    if suscripcion is None:
        return None
    if suscripcion.estado != Suscripcion.Estado.PENDIENTE:
        return suscripcion   # aviso repetido
    estado = obtener_pasarela(nombre_pasarela).consultar_estado(referencia)
    orden_esperada = f"finmicro-{suscripcion.id}-"
    if not estado.orden.startswith(orden_esperada) or estado.monto != suscripcion.plan.precio_mensual_clp:
        logger.warning("Pago %s rechazado: orden o monto no coinciden (%s).", referencia, estado)
        return suscripcion
    if estado.pagado:
        activar_suscripcion_pagada(suscripcion)
    return suscripcion


@transaction.atomic
def activar_suscripcion_pagada(suscripcion: Suscripcion, ahora=None) -> Suscripcion:
    """Activa un período pagado; si hay uno vigente del mismo plan, se suma al final."""
    from core.auditoria import Accion, registrar

    ahora = ahora or timezone.now()
    suscripcion = Suscripcion.objects.select_for_update().get(pk=suscripcion.pk)
    if suscripcion.estado == Suscripcion.Estado.ACTIVA:
        return suscripcion
    vigentes = Suscripcion.objects.select_for_update().filter(
        usuario=suscripcion.usuario, estado=Suscripcion.Estado.ACTIVA
    )
    inicio_periodo = max(
        [ahora] + [s.fecha_fin for s in vigentes if s.plan_id == suscripcion.plan_id and s.fecha_fin]
    )
    vigentes.update(estado=Suscripcion.Estado.CANCELADA)
    suscripcion.estado = Suscripcion.Estado.ACTIVA
    suscripcion.fecha_inicio = ahora
    suscripcion.fecha_fin = inicio_periodo + DURACION_PERIODO
    suscripcion.save(update_fields=["estado", "fecha_inicio", "fecha_fin"])
    registrar(
        Accion.PAGO, usuario=suscripcion.usuario,
        detalle=f"{suscripcion.plan.nombre} pagado con {suscripcion.metodo_pago} hasta {suscripcion.fecha_fin:%d-%m-%Y}",
    )
    return suscripcion


def cambiar_a_basico(usuario, request=None) -> Suscripcion:
    from core.auditoria import Accion, registrar

    with transaction.atomic():
        Suscripcion.objects.filter(usuario=usuario, estado=Suscripcion.Estado.ACTIVA).update(
            estado=Suscripcion.Estado.CANCELADA
        )
        suscripcion = Suscripcion.objects.create(
            usuario=usuario, plan=Plan.objects.get(codigo=Plan.Codigo.BASICO), estado=Suscripcion.Estado.ACTIVA
        )
    registrar(Accion.CAMBIO_PLAN, request=request, usuario=usuario, detalle="Cambio a Plan Básico")
    return suscripcion


# Renovación y vencimiento (RF-28)

NINGUNA, AVISAR, GRACIA, VENCER = "ninguna", "avisar", "gracia", "vencer"


def evaluar_renovacion(fecha_fin: date | None, hoy: date, dias_aviso=DIAS_AVISO_VENCIMIENTO, dias_gracia=DIAS_GRACIA):
    """Acción del día para una suscripción con término `fecha_fin` (inclusive)."""
    if fecha_fin is None:
        return NINGUNA
    dias = (fecha_fin - hoy).days
    if dias > dias_aviso:
        return NINGUNA
    if dias >= 0:
        return AVISAR
    if -dias <= dias_gracia:
        return GRACIA
    return VENCER


def vencer_suscripcion(suscripcion: Suscripcion) -> None:
    """Marca la suscripción como vencida y vuelve al Plan Básico."""
    from core.auditoria import Accion, registrar

    with transaction.atomic():
        suscripcion.estado = Suscripcion.Estado.VENCIDA
        suscripcion.save(update_fields=["estado"])
        asegurar_plan_basico(suscripcion.usuario)
    registrar(Accion.VENCIMIENTO_PLAN, usuario=suscripcion.usuario, detalle=f"{suscripcion.plan.nombre} vencido")
