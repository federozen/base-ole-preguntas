"""Lectura de la configuración, sin secretos escritos en el código.

Streamlit Community Cloud guarda los secretos en ``.streamlit/secrets.toml``.
En local se puede usar el mismo archivo o variables de entorno. Si una clave
está en los dos lados, gana la de los secretos.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

PROVEEDOR_ANTHROPIC = "anthropic"
PROVEEDOR_OPENROUTER = "openrouter"
MODELO_SONNET = "claude-sonnet-5-5"
MODELO_OPENROUTER = "anthropic/claude-sonnet-5.5"
ESFUERZOS = {"low", "medium", "high", "xhigh", "max"}
LIMITE_DEFECTO = 1000
LIMITE_MINIMO = 1
LIMITE_MAXIMO = 5000

CLAVES = (
    "DATABASE_URL",
    "MODO_MOCK",
    "LLM_PROVIDER",
    "LLM_MODEL",
    "ANTHROPIC_API_KEY",
    "OPENROUTER_API_KEY",
    "APP_PASSWORD",
    "LIMITE_FILAS",
    "LLM_EFFORT",
)


class ConfigInvalida(Exception):
    """Falta algo, o un valor no se entiende. El mensaje ya está en castellano."""

    def __init__(self, mensaje: str) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje


@dataclass(frozen=True)
class Config:
    """Lo que la app necesita para arrancar. Las claves viajan acá, no en el código."""

    database_url: str
    modo_mock: bool
    proveedor: str
    modelo: str
    anthropic_api_key: str
    openrouter_api_key: str
    clave_app: str
    limite_filas: int
    esfuerzo: str

    @property
    def tiene_modelo(self) -> bool:
        if self.modo_mock:
            return True
        if self.proveedor == PROVEEDOR_OPENROUTER:
            return bool(self.openrouter_api_key)
        return bool(self.anthropic_api_key)

    def secretos(self) -> list[str]:
        """Textos que no hay que mostrar si un error los repite."""
        encontrados = [
            self.anthropic_api_key,
            self.openrouter_api_key,
            self.clave_app,
        ]
        clave_url = contrasena_de_la_url(self.database_url)
        if clave_url:
            encontrados.append(clave_url)
        if self.database_url and self.database_url.lower() != "mock":
            encontrados.append(self.database_url)
        return [valor for valor in encontrados if valor and len(valor) >= 3]


def cargar_config(valores: dict | None) -> Config:
    """Arma la config a partir de un diccionario plano (secretos o entorno)."""
    datos = {clave: "" for clave in CLAVES}
    for clave, valor in (valores or {}).items():
        if clave in datos and valor is not None:
            datos[clave] = valor

    modo_mock = _es_verdadero(datos["MODO_MOCK"]) or _url_es_mock(datos["DATABASE_URL"])
    url = str(datos["DATABASE_URL"] or "").strip()
    if not modo_mock and not url:
        raise ConfigInvalida(
            "Falta DATABASE_URL. Pegá la cadena del pooler de Supabase "
            "en los secretos, o usá DATABASE_URL = \"mock\" para probar la app "
            "sin la base."
        )

    proveedor = str(datos["LLM_PROVIDER"] or PROVEEDOR_ANTHROPIC).strip().lower()
    if proveedor not in {PROVEEDOR_ANTHROPIC, PROVEEDOR_OPENROUTER}:
        raise ConfigInvalida(
            "LLM_PROVIDER tiene que ser anthropic u openrouter. "
            f"Llegó «{proveedor}»."
        )

    modelo = str(datos["LLM_MODEL"] or "").strip()
    if not modelo:
        modelo = MODELO_SONNET if proveedor == PROVEEDOR_ANTHROPIC else MODELO_OPENROUTER

    esfuerzo = str(datos["LLM_EFFORT"] or "medium").strip().lower()
    if esfuerzo not in ESFUERZOS:
        esfuerzo = "medium"

    return Config(
        database_url=url,
        modo_mock=modo_mock,
        proveedor=proveedor,
        modelo=modelo,
        anthropic_api_key=str(datos["ANTHROPIC_API_KEY"] or "").strip(),
        openrouter_api_key=str(datos["OPENROUTER_API_KEY"] or "").strip(),
        clave_app=str(datos["APP_PASSWORD"] or "").strip(),
        limite_filas=_entero(datos["LIMITE_FILAS"], LIMITE_DEFECTO, LIMITE_MINIMO, LIMITE_MAXIMO),
        esfuerzo=esfuerzo,
    )


def mezclar_fuentes(entorno: dict, secretos: dict | None) -> dict:
    """Los secretos pisan al entorno, salvo que el secreto esté vacío."""
    salida = {}
    for clave in CLAVES:
        if clave in entorno and entorno[clave] not in (None, ""):
            salida[clave] = entorno[clave]
    for clave, valor in (secretos or {}).items():
        if clave in CLAVES and valor not in (None, ""):
            salida[clave] = valor
    return salida


def clave_coincide(ingresada: str, esperada: str) -> bool:
    """Compara la contraseña de la app sin filtrar, por el tiempo, cuál falló."""
    if not esperada:
        return True
    if ingresada is None:
        return False
    try:
        return hmac.compare_digest(
            ingresada.encode("utf-8"),
            esperada.encode("utf-8"),
        )
    except (TypeError, ValueError):
        return False


def con_ssl(url: str) -> str:
    """Supabase espera SSL. Si la cadena no trae sslmode, le agregamos require."""
    partes = urlsplit(url)
    if partes.scheme not in {"postgres", "postgresql"}:
        return url
    consulta = dict(parse_qsl(partes.query, keep_blank_values=True))
    if "sslmode" not in consulta:
        consulta["sslmode"] = "require"
    return urlunsplit(partes._replace(query=urlencode(consulta)))


def contrasena_de_la_url(url: str) -> str:
    if not url or url.lower() == "mock":
        return ""
    try:
        clave = urlsplit(url).password
    except ValueError:
        return ""
    return unquote(clave) if clave else ""


def tapar_secretos(texto: str, secretos: list[str]) -> str:
    """Saca claves de un mensaje de error antes de mostrarlo o de reenviarlo."""
    limpio = texto or ""
    for secreto in secretos:
        if secreto:
            limpio = limpio.replace(secreto, "[secreto]")
    return limpio


def _es_verdadero(valor: object) -> bool:
    if isinstance(valor, bool):
        return valor
    return str(valor or "").strip().lower() in {"1", "true", "si", "sí", "yes"}


def _url_es_mock(valor: object) -> bool:
    return str(valor or "").strip().lower() in {"mock", "mock://"}


def _entero(valor: object, default: int, minimo: int, maximo: int) -> int:
    if valor in (None, ""):
        return default
    try:
        numero = int(str(valor).strip())
    except (TypeError, ValueError):
        return default
    return max(minimo, min(maximo, numero))
