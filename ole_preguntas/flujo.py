"""De la pregunta en castellano a la tabla.

El modelo escribe el SQL, el validador lo revisa y la base lo corre.
Si Postgres o el validador rechazan la consulta, se le pasa el error al
modelo una sola vez. La segunda falla se le muestra a Federico, con el SQL.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ole_preguntas.consulta import ErrorDeConsulta, ResultadoTabla
from ole_preguntas.llm import BorradorSql, ErrorDeModelo
from ole_preguntas.validador_sql import ErrorDeSql, validar_sql

PedirSql = Callable[[str, str], BorradorSql]
CorregirSql = Callable[[str, str, str, str], BorradorSql]
Resumir = Callable[[str, str, ResultadoTabla], str]
Ejecutar = Callable[[str], ResultadoTabla]


@dataclass
class Respuesta:
    pregunta: str
    texto: str
    aclaracion: str
    sql: str | None
    columnas: list[str]
    filas: list[list]
    grafico: str
    eje_x: str
    eje_y: str
    error: str | None
    intento: int


def responder(
    pregunta: str,
    catalogo: str,
    *,
    pedir_sql: PedirSql,
    corregir_sql: CorregirSql,
    resumir: Resumir,
    ejecutar: Ejecutar,
    limite: int,
) -> Respuesta:
    texto_pregunta = " ".join((pregunta or "").split())
    if not texto_pregunta:
        return _vacia(pregunta, "Escribí una pregunta para que pueda armar la consulta.")
    if len(texto_pregunta) > 2000:
        texto_pregunta = texto_pregunta[:2000]

    try:
        borrador = pedir_sql(texto_pregunta, catalogo)
    except ErrorDeModelo as error:
        return _vacia(texto_pregunta, error.mensaje, error=error.mensaje)

    if not borrador.sql.strip():
        return _vacia(
            texto_pregunta,
            borrador.aclaracion or "Con estas tablas no puedo responder esa pregunta.",
            aclaracion=borrador.aclaracion,
        )

    try:
        sql, tabla = _correr(borrador.sql, ejecutar, limite)
        intento = 1
    except (ErrorDeSql, ErrorDeConsulta) as primera:
        try:
            corregido = corregir_sql(
            texto_pregunta,
            catalogo,
            getattr(primera, "sql", None) or borrador.sql,
            primera.mensaje,
        )
        except ErrorDeModelo as error:
            return _fallo(texto_pregunta, borrador, primera.mensaje, error.mensaje, intento=1)
        if not corregido.sql.strip():
            return _vacia(
                texto_pregunta,
                corregido.aclaracion or primera.mensaje,
                aclaracion=corregido.aclaracion,
                error=primera.mensaje,
            )
        borrador = corregido
        try:
            sql, tabla = _correr(borrador.sql, ejecutar, limite)
            intento = 2
        except (ErrorDeSql, ErrorDeConsulta) as segunda:
            return _fallo(texto_pregunta, borrador, segunda.mensaje, None, intento=2)
    except ErrorDeModelo as error:
        return _vacia(texto_pregunta, error.mensaje, error=error.mensaje)

    try:
        texto = resumir(texto_pregunta, sql, tabla)
    except ErrorDeModelo:
        texto = _resumen_de_resguardo(len(tabla.filas))

    return Respuesta(
        pregunta=texto_pregunta,
        texto=texto,
        aclaracion=borrador.aclaracion,
        sql=sql,
        columnas=tabla.columnas,
        filas=tabla.filas,
        grafico=borrador.grafico,
        eje_x=borrador.eje_x,
        eje_y=borrador.eje_y,
        error=None,
        intento=intento,
    )


def _correr(sql: str, ejecutar: Ejecutar, limite: int) -> tuple[str, ResultadoTabla]:
    sql_seguro = validar_sql(sql, limite)
    try:
        tabla = ejecutar(sql_seguro)
    except ErrorDeConsulta as error:
        # Al modelo le pasamos el SQL ya revisado, que es el que Postgres vio.
        raise ErrorDeConsulta(error.mensaje, sql_seguro) from error
    return sql_seguro, tabla


def _resumen_de_resguardo(cantidad: int) -> str:
    if cantidad == 0:
        return (
            "La consulta no trajo filas. Puede ser que el filtro no coincida "
            "con cómo está escrito el dato, o que la base no lo tenga."
        )
    return f"La consulta trajo {cantidad} filas. El detalle está en la tabla."


def _vacia(
    pregunta: str,
    texto: str,
    aclaracion: str = "",
    error: str | None = None,
) -> Respuesta:
    return Respuesta(
        pregunta=pregunta or "",
        texto=texto,
        aclaracion=aclaracion,
        sql=None,
        columnas=[],
        filas=[],
        grafico="ninguno",
        eje_x="",
        eje_y="",
        error=error,
        intento=0,
    )


def _fallo(
    pregunta: str,
    borrador: BorradorSql,
    mensaje: str,
    extra: str | None,
    intento: int,
) -> Respuesta:
    texto = f"No pude correr la consulta. {mensaje}"
    if extra:
        texto = f"{texto} {extra}"
    return Respuesta(
        pregunta=pregunta,
        texto=texto,
        aclaracion=borrador.aclaracion,
        sql=borrador.sql,
        columnas=[],
        filas=[],
        grafico="ninguno",
        eje_x="",
        eje_y="",
        error=mensaje,
        intento=intento,
    )
