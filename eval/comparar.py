"""Compara la tabla que devolvió la app con la respuesta de referencia.

Las reglas son las que pide el archivo de evaluación:

- ``numero_exacto``: un número, en una sola fila.
- ``conjunto``: el mismo conjunto de valores, sin importar el orden.
- ``fecha``: una fecha (ISO o día/mes/año) y, si hace falta, otros valores
  de esa misma fila.
- ``tolerancia``: un número, con un margen absoluto.
- ``filas``: cada fila esperada aparece en el resultado. El orden de las
  filas y el nombre de las columnas no importan. Con ``exacta`` no sobran
  filas.

La deriva de datos no usa esa holgura: compara las filas del SQL de
referencia, ya normalizadas, con la foto guardada.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

REGLAS = ("numero_exacto", "conjunto", "fecha", "tolerancia", "filas")

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_DMY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


@dataclass
class Veredicto:
    ok: bool
    detalle: str


def puntuar(pregunta: dict, columnas: list[str], filas: list[list]) -> Veredicto:
    """Dice si la tabla del modelo cumple la regla de esta pregunta."""
    regla = pregunta["comparacion"]
    if regla not in REGLAS:
        return Veredicto(False, f"Regla desconocida: {regla}.")
    esperadas = _filas(pregunta)
    if regla == "numero_exacto":
        return _numero(esperadas, filas, pregunta.get("una_fila", True))
    if regla == "conjunto":
        return _conjunto(esperadas, filas)
    if regla == "fecha":
        return _fecha(esperadas, filas, pregunta.get("una_fila", True))
    if regla == "tolerancia":
        return _tolerancia(esperadas, filas, float(pregunta["tolerancia"]))
    return _filas_regla(esperadas, filas, pregunta.get("exacta", True))


def deriva(pregunta: dict, columnas: list[str], filas: list[list]) -> Veredicto:
    """La foto guardada y una corrida nueva del SQL de referencia coinciden."""
    esperadas = _filas(pregunta)
    if len(filas) != len(esperadas):
        return Veredicto(
            False,
            f"La referencia ahora trae {len(filas)} filas y la foto tiene {len(esperadas)}.",
        )
    if columnas and pregunta["esperado"].get("columnas"):
        if [str(c) for c in columnas] != [str(c) for c in pregunta["esperado"]["columnas"]]:
            return Veredicto(
                False,
                "Cambiaron los nombres de las columnas de la referencia: "
                + ", ".join(str(c) for c in columnas),
            )
    foto = sorted(_tupla(fila, flexible=False) for fila in esperadas)
    ahora = sorted(_tupla(fila, flexible=False) for fila in filas)
    if foto != ahora:
        return Veredicto(False, "Los valores de la referencia ya no coinciden con la foto.")
    return Veredicto(True, "sin deriva")


def _filas(pregunta: dict) -> list[list]:
    return [list(fila) for fila in pregunta["esperado"]["filas"]]


def _numero(esperadas: list[list], filas: list[list], una_fila: bool) -> Veredicto:
    objetivo = _unico_numero(esperadas)
    if objetivo is None:
        return Veredicto(False, "La foto de un número exacto tiene que traer un solo número.")
    if una_fila and len(filas) != 1:
        return Veredicto(False, f"Esperaba una fila y llegaron {len(filas)}.")
    if any(_mismo_numero(celda, objetivo) for fila in filas for celda in fila):
        return Veredicto(True, "número exacto")
    return Veredicto(False, f"No apareció el número {objetivo}.")


def _conjunto(esperadas: list[list], filas: list[list]) -> Veredicto:
    if len(filas) != len(esperadas):
        return Veredicto(
            False,
            f"Esperaba {len(esperadas)} filas y llegaron {len(filas)}.",
        )
    meta = {_canon(fila[0], flexible=True) for fila in esperadas}
    ancho = max((len(fila) for fila in filas), default=0)
    for indice in range(ancho):
        obtenido = {
            _canon(fila[indice], flexible=True)
            for fila in filas
            if indice < len(fila) and fila[indice] is not None
        }
        if obtenido == meta:
            return Veredicto(True, "conjunto")
    return Veredicto(False, "Ninguna columna tiene el conjunto esperado.")


def _fecha(esperadas: list[list], filas: list[list], una_fila: bool) -> Veredicto:
    if una_fila and len(filas) != 1:
        return Veredicto(False, f"Esperaba una fila y llegaron {len(filas)}.")
    if not _emparejar(esperadas, filas, exacta=una_fila):
        return Veredicto(False, "La fecha o los datos de esa fila no están en el resultado.")
    return Veredicto(True, "fecha")


def _tolerancia(esperadas: list[list], filas: list[list], margen: float) -> Veredicto:
    objetivo = _unico_numero(esperadas)
    if objetivo is None:
        return Veredicto(False, "La foto de una tolerancia tiene que traer un solo número.")
    if len(filas) != 1:
        return Veredicto(False, f"Esperaba una fila y llegaron {len(filas)}.")
    for celda in filas[0]:
        numero = _a_numero(celda)
        if numero is None:
            continue
        if abs(float(numero) - float(objetivo)) <= margen:
            return Veredicto(True, "dentro de la tolerancia")
    return Veredicto(False, f"Ningún valor quedó a {margen} de {objetivo}.")


def _filas_regla(esperadas: list[list], filas: list[list], exacta: bool) -> Veredicto:
    if not _emparejar(esperadas, filas, exacta=exacta):
        cuantas = "sin filas de más" if exacta else "alcanza con que estén"
        return Veredicto(False, f"Las filas esperadas no cierran ({cuantas}).")
    return Veredicto(True, "filas")


def _emparejar(esperadas: list[list], filas: list[list], exacta: bool) -> bool:
    usadas: set[int] = set()
    for esperada in sorted(esperadas, key=len, reverse=True):
        encontrada = False
        for indice, fila in enumerate(filas):
            if indice in usadas:
                continue
            if _cubre(fila, esperada):
                usadas.add(indice)
                encontrada = True
                break
        if not encontrada:
            return False
    if exacta and len(filas) != len(esperadas):
        return False
    return True


def _cubre(fila: list, esperada: list) -> bool:
    pool = [_canon(celda, flexible=True) for celda in fila]
    for valor in esperada:
        clave = _canon(valor, flexible=True)
        if clave not in pool:
            return False
        pool.remove(clave)
    return True


def _unico_numero(esperadas: list[list]):
    numeros = []
    for fila in esperadas:
        for celda in fila:
            numero = _a_numero(celda)
            if numero is not None:
                numeros.append(numero)
    if len(numeros) != 1:
        return None
    return numeros[0]


def _mismo_numero(celda, objetivo) -> bool:
    numero = _a_numero(celda)
    if numero is None:
        return False
    return numero == objetivo or (
        isinstance(numero, float) and isinstance(objetivo, float) and abs(numero - objetivo) < 1e-9
    )


def _tupla(fila: list, flexible: bool) -> tuple:
    return tuple(_canon(celda, flexible=flexible) for celda in fila)


def _canon(valor, flexible: bool):
    if valor is None:
        return ("nulo", None)
    if isinstance(valor, bool):
        return ("bool", valor)
    numero = _a_numero(valor) if not isinstance(valor, str) else None
    if numero is not None:
        return ("num", numero)
    if isinstance(valor, datetime):
        return ("fecha", valor.date().isoformat())
    if isinstance(valor, date):
        return ("fecha", valor.isoformat())
    texto = " ".join(str(valor).split())
    fecha = _fecha_de_texto(texto)
    if fecha:
        return ("fecha", fecha)
    if flexible:
        numero = _a_numero(texto)
        if numero is not None:
            return ("num", numero)
        return ("txt", _sin_tildes(texto))
    return ("txt", texto)


def _a_numero(valor):
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, Decimal):
        if valor == valor.to_integral_value():
            return int(valor)
        return round(float(valor), 6)
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        if abs(valor - round(valor)) < 1e-9:
            return int(round(valor))
        return round(valor, 6)
    if isinstance(valor, str):
        texto = valor.strip().replace(" ", "")
        if not texto:
            return None
        if "," in texto and "." not in texto:
            texto = texto.replace(",", ".")
        try:
            if re.fullmatch(r"[+-]?\d+", texto):
                return int(texto)
            if re.fullmatch(r"[+-]?\d+\.\d+", texto):
                return round(float(texto), 6)
        except ValueError:
            return None
    return None


def _fecha_de_texto(texto: str) -> str | None:
    iso = _ISO.match(texto)
    if iso:
        return _armar_fecha(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
    dmy = _DMY.match(texto)
    if dmy:
        return _armar_fecha(int(dmy.group(3)), int(dmy.group(2)), int(dmy.group(1)))
    return None


def _armar_fecha(anio: int, mes: int, dia: int) -> str | None:
    try:
        return date(anio, mes, dia).isoformat()
    except ValueError:
        return None


def _sin_tildes(texto: str) -> str:
    base = unicodedata.normalize("NFKD", texto)
    sin = "".join(caracter for caracter in base if not unicodedata.combining(caracter))
    return sin.casefold()
