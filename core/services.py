"""Indicadores económicos del día (UF, UTM, dólar, IPC) desde mindicador.cl.

mindicador.cl replica los datos del Banco Central sin requerir
credenciales. El acceso a la red está aislado en esta clase para poder
cambiar de fuente sin tocar las vistas.
"""
import requests
from django.core.cache import cache


class BancoCentralService:
    BASE_URL = "https://mindicador.cl/api"
    TIMEOUT = 6
    # Los indicadores cambian a lo más una vez al día.
    CACHE_TTL_SEGUNDOS = 60 * 60 * 6

    INDICADORES_SOPORTADOS = {"uf", "ipc", "utm", "dolar", "euro", "ivp", "imacec", "tpm"}

    @classmethod
    def _get(cls, ruta: str = ""):
        url = f"{cls.BASE_URL}/{ruta}".rstrip("/")
        respuesta = requests.get(url, timeout=cls.TIMEOUT)
        respuesta.raise_for_status()
        return respuesta.json()

    @classmethod
    def indicadores_del_dia(cls) -> dict:
        """Indicadores del día, con caché de 6 horas."""
        clave = "bcentral:indicadores_del_dia"
        datos = cache.get(clave)
        if datos is None:
            datos = cls._get()
            cache.set(clave, datos, cls.CACHE_TTL_SEGUNDOS)
        return datos

    @classmethod
    def valor_actual(cls, indicador: str):
        indicador = indicador.lower()
        if indicador not in cls.INDICADORES_SOPORTADOS:
            raise ValueError(f"Indicador no soportado: {indicador}")
        return cls.indicadores_del_dia().get(indicador)

    @classmethod
    def historial(cls, indicador: str) -> dict:
        """Serie del último mes para un indicador (uf, ipc, dolar, ...)."""
        indicador = indicador.lower()
        if indicador not in cls.INDICADORES_SOPORTADOS:
            raise ValueError(f"Indicador no soportado: {indicador}")
        clave = f"bcentral:historial:{indicador}"
        datos = cache.get(clave)
        if datos is None:
            datos = cls._get(indicador)
            cache.set(clave, datos, cls.CACHE_TTL_SEGUNDOS)
        return datos