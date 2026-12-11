"""El validador es la puerta de la base: una sola lectura, esquema ole, tope de filas."""

import pytest

from ole_preguntas.validador_sql import ErrorDeSql, validar_sql


def test_select_simple_gana_limite():
    sql = validar_sql("SELECT club FROM ole.titulos_por_club", limite=1000)
    assert "titulos_por_club" in sql
    assert "LIMIT 1000" in sql


def test_respeta_un_limite_mas_chico():
    sql = validar_sql("SELECT club FROM ole.titulos_por_club LIMIT 10", limite=1000)
    assert "LIMIT 10" in sql
    assert "LIMIT 1000" not in sql


def test_baja_un_limite_enorme():
    sql = validar_sql("SELECT club FROM ole.titulos_por_club LIMIT 5000", limite=1000)
    assert "LIMIT 1000" in sql
    assert "LIMIT 5000" not in sql


def test_fetch_chico_se_respeta():
    sql = validar_sql(
        "SELECT club FROM ole.titulos_por_club FETCH FIRST 5 ROWS ONLY",
        limite=1000,
    )
    assert "5" in sql
    assert "LIMIT 1000" not in sql


def test_offset_no_se_pierde():
    sql = validar_sql("SELECT club FROM ole.titulos_por_club OFFSET 3", limite=1000)
    assert "OFFSET" in sql.upper()
    assert "LIMIT 1000" in sql


def test_with_y_union_pasan():
    with_sql = validar_sql(
        "WITH x AS (SELECT club FROM ole.titulos_por_club) SELECT * FROM x",
        limite=50,
    )
    assert "WITH" in with_sql.upper()
    assert "LIMIT 50" in with_sql

    union_sql = validar_sql(
        "SELECT club FROM ole.titulos_por_club UNION SELECT club FROM ole.clubes_lpf",
        limite=20,
    )
    assert "UNION" in union_sql.upper()
    assert "LIMIT 20" in union_sql


def test_intersect_pasa():
    sql = validar_sql(
        "SELECT club FROM ole.titulos_por_club INTERSECT SELECT club FROM ole.clubes_lpf",
        limite=10,
    )
    assert "INTERSECT" in sql.upper()


def test_punto_y_coma_final_y_comentario():
    sql = validar_sql("SELECT club FROM ole.titulos_por_club; -- nada", limite=10)
    assert "LIMIT 10" in sql
    assert "DROP" not in sql.upper()


def test_punto_y_coma_adentro_de_un_texto():
    sql = validar_sql("SELECT ';' AS marca FROM ole.titulos_por_club", limite=10)
    assert "LIMIT 10" in sql


def test_cerco_de_markdown():
    sql = validar_sql("```sql\nSELECT club FROM ole.titulos_por_club\n```", limite=10)
    assert "titulos_por_club" in sql
    assert "LIMIT 10" in sql


def test_count_sigue_siendo_una_lectura():
    sql = validar_sql("SELECT COUNT(*) AS n FROM ole.partidos", limite=1000)
    assert "COUNT" in sql.upper()
    assert "LIMIT 1000" in sql


def test_ilike_y_distinct_on():
    sql = validar_sql(
        "SELECT DISTINCT ON (club) club, fecha FROM ole.ciclos_dt "
        "WHERE club ILIKE '%boca%' ORDER BY club, fecha",
        limite=100,
    )
    assert "boca" in sql.lower()
    assert "LIMIT 100" in sql


def test_baja_el_limite_de_una_subconsulta_sin_tocar_el_conteo():
    sql = validar_sql(
        "SELECT * FROM (SELECT club FROM ole.titulos_por_club LIMIT 9000) AS s",
        limite=1000,
    )
    assert "9000" not in sql
    assert sql.upper().count("LIMIT") >= 2


@pytest.mark.parametrize(
    "sql",
    [
        "",
        "   ",
        "/* solo un comentario */",
        "SELECT 1; SELECT 2",
        "SELECT club FROM ole.titulos_por_club; DROP TABLE ole.titulos_por_club",
        "INSERT INTO ole.titulos_por_club (club) VALUES ('x')",
        "UPDATE ole.partidos SET verificado = 1",
        "DELETE FROM ole.partidos",
        "DROP TABLE ole.partidos",
        "TRUNCATE ole.partidos",
        "ALTER TABLE ole.partidos ADD COLUMN x int",
        "CREATE TABLE ole.x (a int)",
        "GRANT SELECT ON ole.partidos TO public",
        "COPY ole.partidos TO STDOUT",
        "EXPLAIN SELECT * FROM ole.partidos",
        "SELECT * INTO ole.copia FROM ole.partidos",
        "WITH x AS (DELETE FROM ole.partidos RETURNING partido_id) SELECT * FROM x",
        "SELECT * FROM ole.partidos FOR UPDATE",
        "SELECT * FROM ole.partidos FOR SHARE",
        "SELECT * FROM public.usuarios",
        "SELECT * FROM information_schema.columns",
        "SELECT pg_sleep(1)",
        "SELECT pg_catalog.pg_sleep(1)",
        "SELECT set_config('statement_timeout', '0', true)",
        "SELECT pg_read_file('/etc/passwd')",
        "SELECT * FROM ole.partidos, public.secretos",
    ],
)
def test_rechaza(sql):
    with pytest.raises(ErrorDeSql):
        validar_sql(sql, limite=100)


def test_el_mensaje_de_un_insert_no_ejecuta_nada():
    with pytest.raises(ErrorDeSql) as error:
        validar_sql("INSERT INTO ole.partidos (partido_id) VALUES (1)")
    assert "INSERT" in error.value.mensaje.upper()


def test_tabla_sin_esquema_pasa_porque_el_search_path_es_ole():
    sql = validar_sql("SELECT club FROM titulos_por_club", limite=10)
    assert "titulos_por_club" in sql
    assert "LIMIT 10" in sql
