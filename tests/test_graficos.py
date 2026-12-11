"""El gráfico sale solo cuando la tabla tiene una forma que se puede leer."""

import pandas as pd

from ole_preguntas.graficos import elegir_grafico


def test_barras_con_categoria_y_medida():
    df = pd.DataFrame({"arbitro": ["A", "B"], "expulsiones": [7, 5]})
    tipo, eje_x, eje_y = elegir_grafico(df, "barras", "arbitro", "expulsiones")
    assert (tipo, eje_x, eje_y) == ("barras", "arbitro", "expulsiones")


def test_lineas_si_hay_fecha():
    df = pd.DataFrame({"fecha": ["2024-02-10", "2024-02-18"], "partidos": [12, 9]})
    tipo, eje_x, eje_y = elegir_grafico(df, "ninguno", "", "")
    assert tipo == "lineas"
    assert eje_x == "fecha"
    assert eje_y == "partidos"


def test_no_grafica_un_id_ni_una_sola_fila():
    df = pd.DataFrame({"event_id": [1, 2], "partido_id": [3, 4]})
    assert elegir_grafico(df)[0] == "ninguno"
    una = pd.DataFrame({"club": ["Boca"], "n": [1]})
    assert elegir_grafico(una)[0] == "ninguno"


def test_ignora_una_pista_de_eje_que_no_existe():
    df = pd.DataFrame({"club": ["Boca", "River"], "n": [1, 2]})
    tipo, eje_x, eje_y = elegir_grafico(df, "barras", "no_esta", "tampoco")
    assert tipo == "barras"
    assert eje_x == "club"
    assert eje_y == "n"
