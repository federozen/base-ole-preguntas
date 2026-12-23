"""La evaluación se lee, el SQL de referencia pasa el validador y el puntaje no depende de la base."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eval.comparar import _sin_tildes, deriva, puntuar
from eval.correr import cargar_preguntas, main
from ole_preguntas.validador_sql import validar_sql

PREGUNTAS = cargar_preguntas()
POR_ID = {pregunta["id"]: pregunta for pregunta in PREGUNTAS}


def _fila(pregunta_id: str):
    return POR_ID[pregunta_id]["esperado"]["filas"]


def test_hay_ochenta_preguntas_con_id_unico():
    assert len(PREGUNTAS) == 80
    assert len(POR_ID) == 80
    for pregunta in PREGUNTAS:
        assert pregunta["categoria"]
        assert pregunta["pregunta"]
        assert pregunta["esperado"]["filas"]
        assert pregunta["esperado"]["columnas"]


def test_el_sql_de_referencia_pasa_el_validador():
    for pregunta in PREGUNTAS:
        sql = validar_sql(pregunta["sql"], 1000)
        assert "LIMIT" in sql.upper()
        assert "ole." in sql.lower()


def test_los_chequeos_conocidos_estan_en_las_primeras():
    assert _fila("01-boca-river-totales") == [[248, 90, 78, 80, 324, 305]]
    competencias = {fila[0]: fila[1] for fila in _fila("02-boca-river-por-competencia")}
    assert competencias["Campeonato de Primera División"] == 210
    assert competencias["Copa Libertadores"] == 28
    assert _fila("03-racha-boca-primera")[0][2] == 40
    assert _fila("03-racha-boca-primera")[0][0] == "1998-05-05"
    assert _fila("04-racha-racing-primera")[0][2] == 39
    assert _fila("05-racha-river-todas")[0] == ["2018-02-28", "2018-10-07", 31]
    assert _fila("06-ultima-ind-visitante-racing")[0][:4] == [
        "2023-09-30",
        2,
        0,
        "Copa de la Liga Profesional",
    ]
    assert _fila("19-estudiantes-gimnasia-totales") == [[176, 65, 66, 45, 253, 209]]


def test_numero_exacto_acepta_una_fila_con_el_numero_y_un_rotulo():
    pregunta = POR_ID["22-boca-river-sin-fecha"]
    assert puntuar(pregunta, ["rotulo", "sin_fecha"], [["sin fecha", 16]]).ok
    assert not puntuar(pregunta, ["sin_fecha"], [[15]]).ok
    assert not puntuar(pregunta, ["sin_fecha"], [[16], [16]]).ok


def test_filas_ignora_columnas_de_mas_y_el_orden():
    pregunta = POR_ID["01-boca-river-totales"]
    assert puntuar(
        pregunta,
        ["club", "pj", "gb", "e", "gr", "gf", "gc"],
        [["Boca", 248, 90, 78, 80, 324, 305]],
    ).ok
    assert not puntuar(
        pregunta,
        ["pj"],
        [[248], [90]],
    ).ok


def test_fecha_acepta_dia_mes_anio():
    pregunta = POR_ID["06-ultima-ind-visitante-racing"]
    assert puntuar(
        pregunta,
        ["cuando", "gf", "gc", "torneo"],
        [["30/09/2023", 2, 0, "copa de la liga profesional"]],
    ).ok
    assert not puntuar(
        pregunta,
        ["cuando", "gf", "gc", "torneo"],
        [["2023-09-30", 1, 0, "Copa de la Liga Profesional"]],
    ).ok


def test_el_clasico_platense_resuelve_el_alias_con_parentesis():
    pregunta = POR_ID["19-estudiantes-gimnasia-totales"]
    sql = pregunta["sql"]
    assert "Estudiantes (La Plata)" in pregunta["pregunta"]
    assert "Gimnasia y Esgrima (La Plata)" in pregunta["pregunta"]
    assert "ole.sin_tildes('Estudiantes (La Plata)')" in sql
    assert "ole.sin_tildes('Gimnasia y Esgrima (La Plata)')" in sql
    assert "Estudiantes de La Plata" not in sql
    assert "Gimnasia y Esgrima La Plata'" not in sql
    revisado = validar_sql(sql, 1000)
    assert "club_alias" in revisado
    assert "v_partido_equipo" in revisado


def test_sin_tildes_no_iguala_el_parentesis_con_de_la_plata():
    assert _sin_tildes("Estudiantes (La Plata)") == "estudiantes (la plata)"
    assert _sin_tildes("Estudiantes de La Plata") == "estudiantes de la plata"
    assert _sin_tildes("Estudiantes (La Plata)") != _sin_tildes("Estudiantes de La Plata")
    assert _sin_tildes("Gimnasia y Esgrima (La Plata)") == "gimnasia y esgrima (la plata)"
    assert _sin_tildes("Gimnasia y Esgrima La Plata") == "gimnasia y esgrima la plata"
    assert _sin_tildes("Gimnasia y Esgrima (La Plata)") != _sin_tildes(
        "Gimnasia y Esgrima La Plata"
    )
    assert _sin_tildes("Talleres (Córdoba)") != _sin_tildes("Talleres de Córdoba")
    assert _sin_tildes("Newell's Old Boys") == "newell's old boys"


def test_el_historial_platense_no_acepta_el_cero_del_alias_errado():
    pregunta = POR_ID["19-estudiantes-gimnasia-totales"]
    assert puntuar(
        pregunta,
        [
            "partidos",
            "victorias_estudiantes",
            "empates",
            "victorias_gimnasia",
            "goles_estudiantes",
            "goles_gimnasia",
        ],
        [[176, 65, 66, 45, 253, 209]],
    ).ok
    assert not puntuar(
        pregunta,
        [
            "partidos",
            "victorias_estudiantes",
            "empates",
            "victorias_gimnasia",
            "goles_estudiantes",
            "goles_gimnasia",
        ],
        [[0, 0, 0, 0, None, None]],
    ).ok


def test_el_puntaje_no_toma_de_la_plata_como_el_nombre_con_parentesis():
    pregunta = {
        "comparacion": "filas",
        "esperado": {
            "columnas": ["club_canonico", "fechas"],
            "filas": [["Estudiantes (La Plata)", 46], ["Talleres (Córdoba)", 53]],
        },
    }
    assert puntuar(
        pregunta,
        ["club", "fechas"],
        [["Estudiantes (La Plata)", 46], ["Talleres (Cordoba)", 53]],
    ).ok
    assert not puntuar(
        pregunta,
        ["club", "fechas"],
        [["Estudiantes de La Plata", 46], ["Talleres (Córdoba)", 53]],
    ).ok


def test_conjunto_no_mira_el_orden():
    pregunta = {
        "comparacion": "conjunto",
        "esperado": {"columnas": ["dt"], "filas": [["Escudero"], ["Roldán"]]},
    }
    assert puntuar(pregunta, ["nombre", "dias"], [["Roldan", 2], ["Escudero", 2]]).ok
    assert not puntuar(pregunta, ["nombre"], [["Escudero"]]).ok


def test_tolerancia():
    pregunta = POR_ID["69-porcentaje-boca-river"]
    assert puntuar(pregunta, ["porcentaje"], [[36.3]]).ok
    assert puntuar(pregunta, ["porcentaje"], [["36,29"]]).ok
    assert not puntuar(pregunta, ["porcentaje"], [[36.0]]).ok


def test_deriva_normaliza_fechas_y_decimales():
    pregunta = {
        "esperado": {
            "columnas": ["desde", "partidos", "promedio"],
            "filas": [["1998-05-05", 40, 1.306]],
        }
    }
    assert deriva(
        pregunta,
        ["desde", "partidos", "promedio"],
        [[date(1998, 5, 5), 40, float(Decimal("1.306"))]],
    ).ok
    assert not deriva(
        pregunta,
        ["desde", "partidos", "promedio"],
        [["1998-05-05", 39, 1.306]],
    ).ok


def test_sin_secretos_se_salta(monkeypatch, capsys):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("MODO_MOCK", raising=False)
    monkeypatch.setattr("eval.correr.RUTA_SECRETOS", Path("/tmp/no-esta-secrets-ole.toml"))
    assert main([]) == 0
    assert "SALTEADO" in capsys.readouterr().out


def test_listar_no_necesita_la_base(capsys):
    assert main(["--listar"]) == 0
    salida = capsys.readouterr().out
    assert salida.count("\n") == 80
    assert "01-boca-river-totales" in salida


def test_filtro_inexistente_sale_con_error():
    assert main(["--id", "no-existe"]) == 2


def test_el_scorecard_lista_el_sql_cuando_la_tabla_no_cierra(monkeypatch, capsys):
    from ole_preguntas.config import cargar_config
    from ole_preguntas.consulta import ResultadoTabla
    from ole_preguntas.llm import BorradorSql

    from eval import correr

    class Falso:
        def pedir_sql(self, pregunta, catalogo):
            return BorradorSql("SELECT 1 AS n FROM ole.titulos_por_club", "", "ninguno", "", "")

        def corregir_sql(self, *args):
            return self.pedir_sql("", "")

        def resumir(self, *args):
            return "listo"

    monkeypatch.setattr(correr, "ClienteLLM", lambda config: Falso())
    monkeypatch.setattr(
        correr,
        "_ejecutar",
        lambda config, sql: ResultadoTabla(["n"], [[1]]),
    )
    config = cargar_config(
        {"DATABASE_URL": "postgresql://ole:clave@localhost/db", "ANTHROPIC_API_KEY": "sk-test"}
    )
    codigo = correr._correr_modelo(
        [POR_ID["22-boca-river-sin-fecha"]],
        config,
        "catalogo",
        sin_resumen=True,
    )
    assert codigo == 1
    salida = capsys.readouterr().out
    assert "Scorecard: 0/1" in salida
    assert "SQL generado" in salida
    assert "titulos_por_club" in salida


def test_archivo_roto(tmp_path: Path):
    ruta = tmp_path / "mal.yaml"
    ruta.write_text("preguntas: []\n", encoding="utf-8")
    assert main(["--archivo", str(ruta), "--listar"]) == 2
