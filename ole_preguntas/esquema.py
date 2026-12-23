"""Arma el contexto de tablas que ve el modelo.

``schema.json`` es la foto con la que se cargó la base. En cada arranque
(y cada diez minutos) se cruza con ``information_schema.columns`` del
esquema ``ole``. Las vistas materializadas no salen ahí: la consulta de
columnas también lee ``pg_catalog`` para el relkind ``m`` (``club_alias``).
Una tabla o una columna nueva aparece sola, sin tocar este archivo.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

RUTA_ESQUEMA = Path(__file__).resolve().parent.parent / "schema.json"

# Fichas cortas, sacadas de los nombres de tabla y de columna de schema.json.
# Si aparece una tabla que no está acá, igual se le manda el listado de columnas.
DESCRIPCIONES: dict[str, str] = {
    "partidos": (
        "Fuente cruda de partidos de varias competencias. Trae competicion, edicion, "
        "fase, ronda, temporada (texto), marcador, definicion, penales de la tanda, "
        "árbitro y estadio. No trae el detalle de cada gol ni de cada tarjeta. "
        "Para resultados, rachas, historial, local/visitante y hace cuánto, usá "
        "v_partido_equipo: esta tabla se superpone con las otras fuentes."
    ),
    "lpf_2022_2026": (
        "Solo Liga Profesional 2022-2026, fuente cruda. Torneo, fase y anio. Tarjetas, "
        "penales, columnas de VAR y puntos ya calculados (pts_local, pts_visitante y los "
        "pts_*_sin_var). Se une con las tablas det_* por event_id. Para el resultado "
        "del partido, preferí v_partido_equipo; esta tabla sirve para tarjetas y VAR."
    ),
    "arbitros_partidos": (
        "Partidos con el árbitro y los totales del partido: amarillas, "
        "dobles_amarillas, rojas y penales. La competencia está en la columna "
        "competencia (no competicion) y la fase, en instancia."
    ),
    "arbitros": "Un renglón por árbitro: partidos dirigidos, debut y última fecha.",
    "equipos": (
        "Padrón de equipos. nombre, nombre_corto y alias_otras_grafias (otras "
        "grafías en un solo texto), más ciudad, provincia y pais."
    ),
    "ediciones": "Catálogo de ediciones: edicion, competicion, temporada y cuántos partidos hay cargados.",
    "clubes_lpf": "Clubes de la Liga Profesional: club, nombre_corto y jugo_2026 (texto, no booleano).",
    "pases": (
        "Pases. La columna del año se llama ano, sin ñ. Trae ventana, club_origen, "
        "club_destino, tipo y montos."
    ),
    "tribunal": (
        "Sanciones del tribunal de disciplina. club es como vino escrito y "
        "club_canonico es el nombre para agrupar. Se puede unir el boletín con "
        "tribunal_boletines."
    ),
    "tribunal_boletines": "Un renglón por boletín del tribunal: sesion, miembros_presentes y link.",
    "sin_var_2026": "Decisiones de VAR en 2026, con el resultado real y el resultado sin VAR.",
    "jugadores_2026": "Estadísticas de jugadores en 2026: club, minutos, goles, asistencias, tarjetas.",
    "arbitros_conmebol_partidos": (
        "Partidos de copas Conmebol en los que jugó un club argentino, con el "
        "árbitro, el país del árbitro y las tarjetas."
    ),
    "arbitros_conmebol": "Resumen por árbitro de Conmebol: partidos con argentinos, resultados y polémicas.",
    "polemicas_arbitros": "Polémicas puntuales de árbitros, con partido, club argentino y fuente.",
    "alertas_arbitros": "Alerta resumida por árbitro (cantidad de polémicas y última fecha).",
    "nuevos_partidos": (
        "Carga reciente de partidos, fuente cruda, con marcador, VAR, revision y "
        "cargado (texto). Para resultados ya deduplicados, usá v_partido_equipo."
    ),
    "nuevos_sanciones": "Carga reciente de sanciones. Para agrupar, usá club_canonico.",
    "lesiones": "Lesiones: jugador, club, desde, hasta, dias_baja. abierta y cargado son texto.",
    "lesiones_jugadores": "Resumen de lesiones por jugador entre 2022 y 2026.",
    "declaraciones": "Frases de dirigentes, DT y jugadores, con medio, link y estado de chequeo.",
    "personas": "Padrón de las personas que tienen declaraciones cargadas.",
    "cambios_dt": (
        "Cambios de director técnico. precision_fecha avisa que fecha_salida "
        "puede no ser el día exacto."
    ),
    "det_partidos": (
        "Partido a partido de la familia event_id, fuente cruda: tiempos adicionados, "
        "tandas y si el partido también está en lpf_2022_2026. Para resultados, "
        "preferí v_partido_equipo."
    ),
    "det_goles": (
        "Fuente cruda de un gol por fila: autor, asistente, minuto, tipo, equipo y "
        "torneo. Se une por event_id. Para goleadores, preferí v_goles."
    ),
    "det_cambios": "Sustituciones: una fila por jugador que entra. Se une por event_id.",
    "det_rojas": (
        "Una tarjeta roja por fila, con equipo y minuto. No tiene columna de "
        "árbitro: hay que unirla por event_id con lpf_2022_2026 o con otra tabla que sí lo tenga."
    ),
    "det_penales_errados": "Penales errados durante el partido (no los de la tanda). Una fila por penal. Se une por event_id.",
    "det_tandas": "Cada tiro de una tanda de penales. Se une por event_id.",
    "det_discrepancias": "Diferencias de un mismo partido entre lpf_2022_2026 y la otra fuente, por event_id.",
    "planteles": "Plantel por temporada y club: minutos, goles y si el jugador se formó en el club.",
    "planteles_resumen": "Promedios del plantel por club y temporada (edad, formados, extranjeros).",
    "planteles_incompletos": "Jugadores del plantel a los que les falta un dato.",
    "equivalencias_clubes": (
        "Traduce un nombre de una fuente (nombre_fuente, aparece_como) al "
        "nombre_base. Sirve para no perder un club por cómo está escrito."
    ),
    "copaarg_partidos": (
        "Partidos de la Copa Argentina, fuente cruda: edicion, ronda, marcador, "
        "árbitro y estadio. Para resultados, preferí v_partido_equipo."
    ),
    "copaarg_goles": (
        "Goles de la Copa Argentina, fuente cruda. Se unen a copaarg_partidos por "
        "partido_id. Para goleadores, preferí v_goles."
    ),
    "campeones_primera": (
        "Palmarés de Primera, un torneo por fila: campeon, subcampeon, formato, "
        "puntos_por_victoria, goleador_del_torneo. No es el detalle partido a partido. "
        "amateur_o_profesional y reconocido_por_afa son texto."
    ),
    "titulos_por_club": "Títulos acumulados por club, partidos por tipo de torneo.",
    "equivalencias_nombres_oficiales": "Cruza nombre_oficial con nombre_equipos.",
    "ciclos_dt": (
        "Cada ciclo de un DT en un club: fechas, dias_en_el_cargo ya calculado, "
        "partidos, porcentaje de puntos y títulos."
    ),
    "ciclos_dt_resumen": "Promedios de ciclos por club: cuántos DT, duración media, interinos.",
    "fallos_arbitros": "Fallos puntuales de un árbitro: minuto, tipo, equipo favorecido y perjudicado.",
    "fallos_arbitros_control": "Control de si los totales de tarjetas de la tabla cierran con la otra fuente.",
    "club_alias": (
        "Vista materializada de grafías. alias es el texto de origen, alias_norm "
        "es ole.sin_tildes(alias), club_canonico es el nombre para agrupar y pais "
        "separa homónimos (River Plate argentino y River Plate de Montevideo). "
        "Varios club_canonico llevan la ciudad entre paréntesis: Estudiantes (La Plata), "
        "Gimnasia y Esgrima (La Plata), Talleres (Córdoba). ole.sin_tildes no saca "
        "esos paréntesis: «Estudiantes de La Plata» no es el mismo alias. "
        "equipo_id, origen y confianza (alta, dudosa, sin_equivalente, sin_mapeo). "
        "Hay índice único en alias_norm."
    ),
    "v_partido": (
        "Vista auxiliar: un partido ya deduplicado entre lpf_2022_2026, "
        "nuevos_partidos, copaarg_partidos, det_partidos y partidos. Local y "
        "visitante van en la misma fila. Para resultados, rachas, historial, "
        "local/visitante y hace cuánto, usá v_partido_equipo."
    ),
    "v_partido_equipo": (
        "Una fila por equipo y partido, todas las competencias, sin duplicar fuentes. "
        "fecha, competencia, torneo, fase, equipo, rival, condicion (local o "
        "visitante), gf, gc, resultado (G/E/P según el marcador, no la tanda), pts, "
        "definicion, penales_favor, penales_contra, tanda_favor, tanda_contra, "
        "arbitro, fuente, n_fuentes, equipo_pais y rival_pais. Unos 2628 partidos "
        "tienen fecha NULL. Es la vista para resultados, rachas, historial, "
        "local/visitante y hace cuánto."
    ),
    "v_goles": (
        "Un gol por fila, con el club ya canonizado: det_goles (Liga Profesional y "
        "Copa de la Liga) más copaarg_goles (Copa Argentina). autor, equipo, rival, "
        "minuto, tipo, competencia, fecha, torneo, asistente (NULL en la Copa "
        "Argentina), local, visitante y fuente. No cubre el gol a gol anterior a "
        "esas fuentes."
    ),
}


@dataclass
class Columna:
    nombre: str
    tipo: str
    nueva: bool = False


@dataclass
class Tabla:
    nombre: str
    descripcion: str
    columnas: list[Columna] = field(default_factory=list)
    indices: list[str] = field(default_factory=list)
    nueva: bool = False
    ausente: bool = False


@dataclass
class Catalogo:
    tablas: list[Tabla]
    columnas_que_ya_no_estan: list[str]
    leido_de_la_base: bool

    @property
    def cantidad(self) -> int:
        return sum(1 for tabla in self.tablas if not tabla.ausente)


def cargar_estatico(ruta: Path | None = None) -> dict[str, dict]:
    """Lee schema.json. La clave es el nombre de la tabla."""
    archivo = ruta or RUTA_ESQUEMA
    data = json.loads(archivo.read_text(encoding="utf-8"))
    tablas: dict[str, dict] = {}
    for tabla in data["tables"]:
        nombre = str(tabla["name"]).lower()
        tablas[nombre] = {
            "columnas": [
                (str(columna["name"]).lower(), str(columna["type"]).lower())
                for columna in tabla.get("columns", [])
            ],
            "indices": [str(indice).lower() for indice in tabla.get("indexes", [])],
        }
    return tablas


def armar_catalogo(
    estatico: dict[str, dict],
    vivas: list[tuple[str, str, str]] | None,
) -> Catalogo:
    """Cruza la foto del archivo con las columnas que devolvió information_schema.

    ``vivas`` es una lista de (tabla, columna, tipo). Si es None, no se pudo
    leer la base y el catálogo queda solo con schema.json.
    """
    if vivas is None:
        tablas = [
            Tabla(
                nombre=nombre,
                descripcion=DESCRIPCIONES.get(nombre, "Sin ficha en el glosario."),
                columnas=[Columna(col, tipo) for col, tipo in info["columnas"]],
                indices=list(info["indices"]),
            )
            for nombre, info in estatico.items()
        ]
        return Catalogo(tablas=tablas, columnas_que_ya_no_estan=[], leido_de_la_base=False)

    en_vivo: dict[str, list[tuple[str, str]]] = {}
    for tabla, columna, tipo in vivas:
        en_vivo.setdefault(str(tabla).lower(), []).append(
            (str(columna).lower(), str(tipo).lower())
        )

    nombres = list(dict.fromkeys([*estatico.keys(), *en_vivo.keys()]))
    tablas: list[Tabla] = []
    faltantes: list[str] = []
    for nombre in nombres:
        info = estatico.get(nombre)
        columnas_vivas = en_vivo.get(nombre)
        if columnas_vivas is None:
            assert info is not None
            tablas.append(
                Tabla(
                    nombre=nombre,
                    descripcion=DESCRIPCIONES.get(nombre, "Sin ficha en el glosario."),
                    columnas=[Columna(col, tipo) for col, tipo in info["columnas"]],
                    indices=list(info["indices"]),
                    ausente=True,
                )
            )
            continue

        estaticas = dict(info["columnas"]) if info else {}
        columnas = []
        vistos = set()
        for col, tipo in columnas_vivas:
            vistos.add(col)
            columnas.append(Columna(col, tipo, nueva=col not in estaticas))
        if info:
            for col, _tipo in info["columnas"]:
                if col not in vistos:
                    faltantes.append(f"ole.{nombre}.{col}")
        tablas.append(
            Tabla(
                nombre=nombre,
                descripcion=DESCRIPCIONES.get(
                    nombre,
                    "Tabla nueva: no estaba en schema.json. Usá solo estas columnas.",
                ),
                columnas=columnas,
                indices=list(info["indices"]) if info else [],
                nueva=info is None,
            )
        )
    return Catalogo(tablas=tablas, columnas_que_ya_no_estan=faltantes, leido_de_la_base=True)


def texto_del_catalogo(catalogo: Catalogo) -> str:
    """Texto plano para pegar en el prompt. Sin ids de planillas ni rutas de CSV."""
    if catalogo.leido_de_la_base:
        origen = (
            "Listado cruzado con information_schema.columns del esquema ole "
            "y, para las vistas materializadas, con pg_catalog. "
            "Si una columna dice «nueva», está en la base y no estaba en schema.json: se puede usar."
        )
    else:
        origen = (
            "No se pudo leer information_schema. Este listado sale solo de schema.json "
            "y puede estar un paso atrás de la base."
        )

    bloques = [
        f"Esquema ole, Postgres 17. {origen}",
        f"Tablas visibles: {catalogo.cantidad}.",
    ]
    for tabla in catalogo.tablas:
        if tabla.ausente:
            bloques.append(
                f"\n### ole.{tabla.nombre} [ya no aparece en information_schema: no la uses]"
            )
            continue
        marca = " [tabla nueva]" if tabla.nueva else ""
        bloques.append(f"\n### ole.{tabla.nombre}{marca}")
        bloques.append(tabla.descripcion)
        if tabla.indices:
            bloques.append("Índices: " + ", ".join(tabla.indices) + ".")
        for columna in tabla.columnas:
            extra = " [columna nueva]" if columna.nueva else ""
            bloques.append(f"- {columna.nombre} {columna.tipo}{extra}")

    if catalogo.columnas_que_ya_no_estan:
        bloques.append(
            "\nColumnas de schema.json que ya no están en la base. No las uses:\n- "
            + "\n- ".join(catalogo.columnas_que_ya_no_estan)
        )
    return "\n".join(bloques)
