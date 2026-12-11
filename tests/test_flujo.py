"""El flujo, con un modelo y una base de mentira: un reintento y nada más."""

from ole_preguntas.consulta import ErrorDeConsulta, ResultadoTabla
from ole_preguntas.flujo import responder
from ole_preguntas.llm import BorradorSql, ErrorDeModelo


def _borrador(sql: str, grafico: str = "barras") -> BorradorSql:
    return BorradorSql(sql=sql, aclaracion="criterio", grafico=grafico, eje_x="club", eje_y="n")


def _armar(respuestas: list, ejecuciones: list, resumenes: list | None = None):
    resumenes = resumenes if resumenes is not None else []

    def pedir(pregunta, catalogo):
        return respuestas.pop(0)

    def corregir(pregunta, catalogo, sql, error):
        return respuestas.pop(0)

    def ejecutar(sql):
        ejecuciones.append(sql)
        resultado = respuestas_ejecutar.pop(0)
        if isinstance(resultado, Exception):
            raise resultado
        return resultado

    def resumir(pregunta, sql, tabla):
        resumenes.append((sql, tabla))
        return f"Tragué {len(tabla.filas)} filas."

    return pedir, corregir, ejecutar, resumir


respuestas_ejecutar: list = []


def test_camino_feliz_corre_el_sql_revisado():
    global respuestas_ejecutar
    respuestas_ejecutar = [ResultadoTabla(["club", "n"], [["Boca", 3]])]
    hechas: list = []
    pedir, corregir, ejecutar, resumir = _armar(
        [_borrador("SELECT club, COUNT(*) AS n FROM ole.titulos_por_club GROUP BY club")],
        hechas,
    )
    respuesta = responder(
        "¿cuántos títulos?",
        "catalogo",
        pedir_sql=pedir,
        corregir_sql=corregir,
        resumir=resumir,
        ejecutar=ejecutar,
        limite=100,
    )
    assert respuesta.error is None
    assert respuesta.intento == 1
    assert respuesta.filas == [["Boca", 3]]
    assert "LIMIT 100" in hechas[0]
    assert "titulos_por_club" in hechas[0]
    assert "Tragué 1 filas." in respuesta.texto


def test_un_error_de_sql_se_reintenta_una_vez():
    global respuestas_ejecutar
    respuestas_ejecutar = [
        ErrorDeConsulta('column "x" does not exist'),
        ResultadoTabla(["club"], [["Boca"]]),
    ]
    hechas: list = []
    vistos: list = []

    def pedir(pregunta, catalogo):
        return _borrador("SELECT x FROM ole.titulos_por_club")

    def corregir(pregunta, catalogo, sql, error):
        vistos.append((sql, error))
        return _borrador("SELECT club FROM ole.titulos_por_club")

    def ejecutar(sql):
        hechas.append(sql)
        resultado = respuestas_ejecutar.pop(0)
        if isinstance(resultado, Exception):
            raise resultado
        return resultado

    respuesta = responder(
        "listame los clubes",
        "catalogo",
        pedir_sql=pedir,
        corregir_sql=corregir,
        resumir=lambda *args: "Listo, una fila.",
        ejecutar=ejecutar,
        limite=50,
    )
    assert respuesta.intento == 2
    assert respuesta.error is None
    assert len(hechas) == 2
    assert "does not exist" in vistos[0][1]
    assert "LIMIT" in vistos[0][0]


def test_dos_fallos_no_piden_un_tercer_intento():
    global respuestas_ejecutar
    respuestas_ejecutar = [
        ErrorDeConsulta("primera"),
        ErrorDeConsulta("segunda"),
    ]
    correcciones = {"n": 0}

    def pedir(pregunta, catalogo):
        return _borrador("SELECT club FROM ole.titulos_por_club")

    def corregir(pregunta, catalogo, sql, error):
        correcciones["n"] += 1
        return _borrador("SELECT club FROM ole.titulos_por_club WHERE club ILIKE '%boca%'")

    def ejecutar(sql):
        resultado = respuestas_ejecutar.pop(0)
        raise resultado

    respuesta = responder(
        "boca",
        "catalogo",
        pedir_sql=pedir,
        corregir_sql=corregir,
        resumir=lambda *args: "no debería llegar",
        ejecutar=ejecutar,
        limite=10,
    )
    assert correcciones["n"] == 1
    assert respuesta.error == "segunda"
    assert "No pude correr" in respuesta.texto
    assert respuesta.sql


def test_si_el_validador_rechaza_tambien_hay_un_solo_reintento():
    def pedir(pregunta, catalogo):
        return _borrador("DROP TABLE ole.partidos")

    def corregir(pregunta, catalogo, sql, error):
        assert "DROP" in error.upper() or "Solo" in error or "Llegó" in error
        return _borrador("SELECT club FROM ole.titulos_por_club")

    hechas = []

    def ejecutar(sql):
        hechas.append(sql)
        return ResultadoTabla(["club"], [["Boca"]])

    respuesta = responder(
        "borrar",
        "catalogo",
        pedir_sql=pedir,
        corregir_sql=corregir,
        resumir=lambda *args: "ahora sí",
        ejecutar=ejecutar,
        limite=10,
    )
    assert respuesta.intento == 2
    assert len(hechas) == 1
    assert hechas[0].upper().startswith("SELECT")


def test_sql_vacio_no_toca_la_base():
    def pedir(pregunta, catalogo):
        return BorradorSql("", "Eso no está en la base.", "ninguno", "", "")

    def ejecutar(sql):
        raise AssertionError("no tenía que consultar")

    respuesta = responder(
        "¿quién ganó el mundial?",
        "catalogo",
        pedir_sql=pedir,
        corregir_sql=lambda *args: ejecutar(""),
        resumir=lambda *args: "no",
        ejecutar=ejecutar,
        limite=10,
    )
    assert respuesta.sql is None
    assert "no está" in respuesta.texto
    assert respuesta.filas == []


def test_error_del_modelo_no_consulta():
    def pedir(pregunta, catalogo):
        raise ErrorDeModelo("Falta ANTHROPIC_API_KEY en los secretos.")

    def ejecutar(sql):
        raise AssertionError("no tenía que consultar")

    respuesta = responder(
        "hola",
        "catalogo",
        pedir_sql=pedir,
        corregir_sql=pedir,
        resumir=lambda *args: "no",
        ejecutar=ejecutar,
        limite=10,
    )
    assert "ANTHROPIC_API_KEY" in respuesta.texto
    assert respuesta.sql is None
