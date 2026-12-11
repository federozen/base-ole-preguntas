"""Elige un gráfico cuando la tabla lo banca, y no cuando no.

Barras: una columna de texto y una numérica, pocas filas.
Líneas: una fecha y una numérica.
Si el modelo sugirió ejes que existen, se respetan. Si no, se mira la tabla.
Las columnas que son ids no se usan como medida.
"""

from __future__ import annotations

import pandas as pd

TOPE_FILAS = 40


def elegir_grafico(
    df: pd.DataFrame,
    pista_tipo: str = "ninguno",
    pista_x: str = "",
    pista_y: str = "",
) -> tuple[str, str | None, str | None]:
    if df is None or df.empty or len(df) < 2 or len(df) > TOPE_FILAS:
        return "ninguno", None, None

    datos = _con_fechas(df)
    numericas = [
        columna
        for columna in datos.columns
        if pd.api.types.is_numeric_dtype(datos[columna]) and not _es_id(columna)
    ]
    if not numericas:
        return "ninguno", None, None

    fechas = [
        columna
        for columna in datos.columns
        if pd.api.types.is_datetime64_any_dtype(datos[columna])
    ]
    textos = [
        columna
        for columna in datos.columns
        if columna not in numericas and columna not in fechas
    ]

    if (
        pista_tipo == "lineas"
        and pista_x in datos.columns
        and pista_y in numericas
    ):
        return "lineas", pista_x, pista_y
    if (
        pista_tipo == "barras"
        and pista_x in datos.columns
        and pista_y in numericas
        and datos[pista_x].nunique(dropna=True) <= TOPE_FILAS
    ):
        return "barras", pista_x, pista_y

    if fechas:
        return "lineas", fechas[0], numericas[0]
    if textos and datos[textos[0]].nunique(dropna=True) <= 25:
        return "barras", textos[0], numericas[0]
    return "ninguno", None, None


def preparar_para_grafico(df: pd.DataFrame) -> pd.DataFrame:
    return _con_fechas(df)


def _con_fechas(df: pd.DataFrame) -> pd.DataFrame:
    salida = df.copy()
    for columna in salida.columns:
        if not _parece_fecha(columna, salida[columna]):
            continue
        convertida = pd.to_datetime(salida[columna], errors="coerce")
        if convertida.notna().sum() >= 2:
            salida[columna] = convertida
    return salida


def _parece_fecha(nombre: str, serie: pd.Series) -> bool:
    if pd.api.types.is_datetime64_any_dtype(serie):
        return True
    if not pd.api.types.is_object_dtype(serie) and not pd.api.types.is_string_dtype(serie):
        return False
    if "fecha" not in nombre.lower() and not nombre.lower().endswith("_el"):
        return False
    return True


def _es_id(nombre: str) -> bool:
    limpio = nombre.lower()
    return limpio == "id" or limpio.endswith("_id") or limpio.startswith("id_")
