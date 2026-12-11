"""Las preguntas de ejemplo tienen que pasar el validador y devolver una tabla simulada."""

from ole_preguntas.ejemplos import EJEMPLOS
from ole_preguntas.mock import borrador_simulado, ejecutar_simulado
from ole_preguntas.validador_sql import validar_sql


def test_cada_ejemplo_corre_en_el_modo_de_prueba():
    assert len(EJEMPLOS) >= 4
    for pregunta in EJEMPLOS:
        borrador = borrador_simulado(pregunta)
        sql = validar_sql(borrador.sql, limite=1000)
        tabla = ejecutar_simulado(sql)
        assert tabla.columnas
        assert len(tabla.filas) >= 2
        assert "LIMIT" in sql.upper()
