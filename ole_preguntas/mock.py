"""Base y modelo de mentira, para correr la app sin secretos ni Postgres.

Los números no salen de la base de Olé: se arman a partir de los alias del
SELECT para que se vean la tabla, el CSV y el gráfico. La interfaz lo dice
en un cartel, para que no se confundan con un dato publicable.
"""

from __future__ import annotations

import unicodedata

import sqlglot
from sqlglot import exp

from ole_preguntas.consulta import ResultadoTabla
from ole_preguntas.esquema import cargar_estatico
from ole_preguntas.llm import BorradorSql

_FILAS = 4

# Nombres a propósito falsos. Si se parecen a un árbitro o a un club de verdad,
# alguien puede publicar el modo de prueba sin darse cuenta.
_LISTAS: dict[str, list] = {
    "arbitro": ["Árbitro de prueba A", "Árbitro de prueba B", "Árbitro de prueba C", "Árbitro de prueba D"],
    "autor": ["Jugador de prueba A", "Jugador de prueba B", "Jugador de prueba C", "Jugador de prueba D"],
    "dt": ["DT de prueba A", "DT de prueba B", "DT de prueba C", "DT de prueba D"],
    "club": ["Club de prueba A", "Club de prueba B", "Club de prueba C", "Club de prueba D"],
    "equipo": ["Club de prueba A", "Club de prueba B", "Club de prueba C", "Club de prueba D"],
    "rival": ["Rival de prueba A", "Rival de prueba B", "Rival de prueba C", "Rival de prueba D"],
    "fecha": ["2024-02-10", "2024-02-18", "2024-03-02", "2024-03-09"],
    "goles": [18, 14, 12, 11],
    "expulsiones": [7, 5, 4, 3],
    "partidos": [12, 9, 7, 4],
    "partidos_sancion": [14, 11, 8, 6],
    "titulos_totales": [72, 38, 18, 18],
    "dias_en_el_cargo": [11, 24, 45, 80],
    "resultado": ["no perdió", "no perdió", "no perdió", "perdió"],
}


def columnas_simuladas() -> list[tuple[str, str, str]]:
    """Imita lo que devolvería information_schema, usando schema.json."""
    filas = []
    for nombre, info in cargar_estatico().items():
        for columna, tipo in info["columnas"]:
            filas.append((nombre, columna, tipo))
    return filas


def borrador_simulado(pregunta: str, _catalogo: str = "") -> BorradorSql:
    clave = _plano(pregunta)
    if "arbitro" in clave and "boca" in clave:
        return BorradorSql(
            sql="""
            SELECT l.arbitro, COUNT(*) AS expulsiones
            FROM ole.det_rojas AS r
            JOIN ole.lpf_2022_2026 AS l ON l.event_id = r.event_id
            WHERE r.equipo ILIKE '%boca%'
            GROUP BY l.arbitro
            ORDER BY expulsiones DESC
            """,
            aclaracion="Modo de prueba. Contaría las rojas de det_rojas unidas al árbitro por event_id.",
            grafico="barras",
            eje_x="arbitro",
            eje_y="expulsiones",
        )
    if "racha" in clave or "sin perder" in clave:
        return BorradorSql(
            sql="""
            WITH eq AS (
              SELECT DISTINCT club_canonico
              FROM ole.club_alias
              WHERE alias_norm = ole.sin_tildes('River Plate')
                AND pais = 'ARG'
            ),
            partidos_river AS (
              SELECT
                v.fecha,
                CASE WHEN v.resultado IN ('G', 'E') THEN 1 ELSE 0 END AS no_perdio
              FROM ole.v_partido_equipo AS v
              JOIN eq ON eq.club_canonico = v.equipo
              WHERE v.fecha IS NOT NULL
                AND v.resultado IS NOT NULL
                AND v.fuente = 'lpf_2022_2026'
            ),
            marcados AS (
              SELECT
                fecha,
                no_perdio,
                SUM(CASE WHEN no_perdio = 0 THEN 1 ELSE 0 END) OVER (ORDER BY fecha) AS grupo
              FROM partidos_river
            )
            SELECT MIN(fecha) AS fecha, COUNT(*) AS partidos
            FROM marcados
            WHERE no_perdio = 1
            GROUP BY grupo
            ORDER BY partidos DESC
            """,
            aclaracion=(
                "Modo de prueba. La racha sale de v_partido_equipo, "
                "con River resuelto en club_alias. Se corta cuando resultado es P."
            ),
            grafico="barras",
            eje_x="fecha",
            eje_y="partidos",
        )
    if "goleador" in clave or "det_goles" in clave:
        return BorradorSql(
            sql="""
            SELECT autor, COUNT(*) AS goles
            FROM ole.v_goles
            WHERE fuente = 'det_goles'
            GROUP BY autor
            ORDER BY goles DESC
            LIMIT 10
            """,
            aclaracion="Modo de prueba. Cada fila de v_goles con fuente det_goles es un gol.",
            grafico="barras",
            eje_x="autor",
            eje_y="goles",
        )
    if "ciclo" in clave or "director tecnico" in clave:
        return BorradorSql(
            sql="""
            SELECT dt, club, dias_en_el_cargo
            FROM ole.ciclos_dt
            WHERE fecha_salida IS NOT NULL
            ORDER BY dias_en_el_cargo ASC
            LIMIT 10
            """,
            aclaracion="Modo de prueba. dias_en_el_cargo ya viene calculado en ciclos_dt.",
            grafico="barras",
            eje_x="dt",
            eje_y="dias_en_el_cargo",
        )
    if "sancion" in clave or "tribunal" in clave:
        return BorradorSql(
            sql="""
            SELECT club_canonico AS club, SUM(partidos) AS partidos_sancion
            FROM ole.tribunal
            GROUP BY club_canonico
            ORDER BY partidos_sancion DESC
            LIMIT 15
            """,
            aclaracion="Modo de prueba. Agrupé por club_canonico, que es el nombre normalizado.",
            grafico="barras",
            eje_x="club",
            eje_y="partidos_sancion",
        )
    return BorradorSql(
        sql="""
        SELECT club, titulos_totales
        FROM ole.titulos_por_club
        ORDER BY titulos_totales DESC
        LIMIT 15
        """,
        aclaracion="Modo de prueba. No reconocí la pregunta y mostré el palmarés de titulos_por_club.",
        grafico="barras",
        eje_x="club",
        eje_y="titulos_totales",
    )


def ejecutar_simulado(sql: str) -> ResultadoTabla:
    columnas = _columnas_de_salida(sql)
    filas = []
    for indice in range(_FILAS):
        filas.append([_valor(columna, indice) for columna in columnas])
    return ResultadoTabla(columnas=columnas, filas=filas)


def resumen_simulado(pregunta: str, sql: str, tabla: ResultadoTabla) -> str:
    del pregunta, sql
    return (
        "Modo de prueba: estos números son simulados y no salieron de la base de Olé. "
        f"Armé {len(tabla.filas)} filas de ejemplo para que veas la tabla, el SQL y el gráfico."
    )


def _columnas_de_salida(sql: str) -> list[str]:
    try:
        arbol = sqlglot.parse_one(sql, dialect="postgres")
    except Exception:
        return ["resultado"]
    # El SELECT de afuera es la raíz. En un WITH, los SELECT de las CTE
    # quedan adentro y no son las columnas que ve la tabla.
    select = arbol if isinstance(arbol, exp.Select) else None
    if isinstance(arbol, exp.Union) and isinstance(arbol.this, exp.Select):
        select = arbol.this
    if not isinstance(select, exp.Select):
        return ["resultado"]
    nombres = []
    for expresion in select.expressions:
        nombre = expresion.alias_or_name or "columna"
        nombres.append(str(nombre).strip('"') or "columna")
    return nombres or ["resultado"]


def _valor(columna: str, indice: int) -> object:
    clave = columna.lower()
    if clave in _LISTAS:
        return _LISTAS[clave][indice % len(_LISTAS[clave])]
    for pista, valores in _LISTAS.items():
        if pista in clave:
            return valores[indice % len(valores)]
    if clave.endswith("_id") or clave == "id":
        return indice + 1
    return f"{columna} {indice + 1}"


def _plano(texto: str) -> str:
    descompuesto = unicodedata.normalize("NFD", texto.lower())
    return "".join(letra for letra in descompuesto if unicodedata.category(letra) != "Mn")
