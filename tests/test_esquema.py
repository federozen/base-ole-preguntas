"""El catálogo sale de schema.json y se actualiza con las columnas vivas."""

from ole_preguntas.esquema import (
    DESCRIPCIONES,
    armar_catalogo,
    cargar_estatico,
    texto_del_catalogo,
)
from ole_preguntas.prompt import (
    EJEMPLO_CLASICO_PLATENSE,
    EJEMPLO_HISTORIAL,
    EJEMPLO_RACHA,
    EJEMPLO_ULTIMO_TRIUNFO,
    prompt_del_sistema,
)
from ole_preguntas.validador_sql import validar_sql


def test_schema_json_tiene_ficha_para_cada_tabla():
    estatico = cargar_estatico()
    assert len(estatico) >= 40
    assert "det_rojas" in estatico
    assert "ciclos_dt" in estatico
    assert "copaarg_goles" in estatico
    faltan = sorted(set(estatico) - set(DESCRIPCIONES))
    assert faltan == []


def test_una_columna_nueva_entra_y_una_vieja_se_marca():
    estatico = {
        "partidos": {
            "columnas": [("fecha", "date"), ("hora", "text")],
            "indices": ["fecha"],
        }
    }
    vivas = [
        ("partidos", "fecha", "date"),
        ("partidos", "columna_nueva", "text"),
        ("tabla_nueva", "dato", "integer"),
    ]
    catalogo = armar_catalogo(estatico, vivas)
    texto = texto_del_catalogo(catalogo)
    assert "columna_nueva" in texto
    assert "columna nueva" in texto
    assert "tabla_nueva" in texto
    assert "tabla nueva" in texto
    assert "ole.partidos.hora" in texto
    assert catalogo.leido_de_la_base
    assert catalogo.cantidad == 2


def test_sin_information_schema_queda_el_archivo():
    estatico = cargar_estatico()
    catalogo = armar_catalogo(estatico, None)
    texto = texto_del_catalogo(catalogo)
    assert "schema.json" in texto
    assert "det_goles" in texto
    assert catalogo.leido_de_la_base is False


def test_el_prompt_explica_las_convenciones_y_el_catalogo():
    estatico = cargar_estatico()
    vivas = [(tabla, col, tipo) for tabla, info in estatico.items() for col, tipo in info["columnas"]]
    vivas.append(("partidos", "columna_nueva", "text"))
    texto = texto_del_catalogo(armar_catalogo(estatico, vivas))
    prompt = prompt_del_sistema(texto, 1000)
    for frase in (
        "club_canonico",
        "event_id",
        "ano",
        "No inventes",
        "search_path",
        "en_ranking",
        "dobles_amarillas",
        "columna_nueva",
        "v_partido_equipo",
        "v_goles",
        "ole.sin_tildes",
        "Montevideo",
        "2628",
        "Estudiantes (La Plata)",
        "Gimnasia y Esgrima (La Plata)",
        "Estudiantes de La Plata",
        "Talleres (Córdoba)",
    ):
        assert frase in prompt
    assert "club_alias" in estatico
    assert "v_partido" in estatico
    for sql in (
        EJEMPLO_HISTORIAL,
        EJEMPLO_RACHA,
        EJEMPLO_ULTIMO_TRIUNFO,
        EJEMPLO_CLASICO_PLATENSE,
    ):
        assert sql in prompt
        revisado = validar_sql(sql, limite=1000)
        assert "v_partido_equipo" in revisado
        assert "sin_tildes" in revisado
    assert "Estudiantes (La Plata)" in EJEMPLO_CLASICO_PLATENSE
    assert "Gimnasia y Esgrima (La Plata)" in EJEMPLO_CLASICO_PLATENSE
    assert "Estudiantes de La Plata" not in EJEMPLO_CLASICO_PLATENSE
    assert "Gimnasia y Esgrima La Plata" not in EJEMPLO_CLASICO_PLATENSE
