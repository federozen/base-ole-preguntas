"""La conexión se abre en solo lectura y sin prepared statements."""

import inspect
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import psycopg
import pytest

from ole_preguntas.consulta import (
    STATEMENT_TIMEOUT,
    ejecutar_en_postgres,
    listar_columnas_postgres,
    normalizar_valor,
)


class _Cursor:
    def __init__(self, conexion):
        self.conexion = conexion
        self.description = [SimpleNamespace(name="club"), SimpleNamespace(name="n")]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql):
        self.conexion.sqls.append(sql)

    def fetchmany(self, n):
        self.conexion.tope = n
        return [("Boca", Decimal("3")), ("River", date(2024, 3, 2))]


class _Conexion:
    """Misma firma que psycopg.Connection.transaction: sin kwargs libres.

    Si alguien vuelve a pasar ``readonly=``, esto tira TypeError, igual que
    la librería. El solo lectura es el atributo ``read_only``.
    """

    def __init__(self):
        self.sqls = []
        self.read_only = None
        self.cerrada = False
        self.tope = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def transaction(self, savepoint_name=None, force_rollback=False):
        inspect.signature(psycopg.Connection.transaction).bind(
            self, savepoint_name, force_rollback
        )
        return self

    def cursor(self):
        return _Cursor(self)

    def close(self):
        self.cerrada = True


def test_corre_en_solo_lectura_sin_preparar(monkeypatch):
    conexion = _Conexion()

    def conectar(url, prepare_threshold=None, connect_timeout=None):
        assert prepare_threshold is None
        assert "sslmode=require" in url
        assert connect_timeout == 15
        return conexion

    monkeypatch.setattr(psycopg, "connect", conectar)
    resultado = ejecutar_en_postgres(
        "postgresql://ole_lectura.fpbrffpdtnojwunlifyp:clave@pooler:6543/postgres",
        "SELECT club, n FROM ole.titulos_por_club LIMIT 10",
        10,
        ["clave"],
    )
    assert conexion.read_only is True
    assert any("statement_timeout" in sql and STATEMENT_TIMEOUT in sql for sql in conexion.sqls)
    assert conexion.cerrada is True
    assert conexion.tope == 10
    assert resultado.columnas == ["club", "n"]
    assert resultado.filas[0] == ["Boca", 3]
    assert resultado.filas[1][1] == "2024-03-02"


def test_un_error_no_muestra_la_contrasena(monkeypatch):
    def conectar(url, prepare_threshold=None, connect_timeout=None):
        raise RuntimeError(f"falló {url} con la clave super-secreta")

    monkeypatch.setattr(psycopg, "connect", conectar)
    from ole_preguntas.consulta import ErrorDeConsulta

    try:
        ejecutar_en_postgres(
            "postgresql://ole_lectura.ref:super-secreta@pooler:6543/postgres",
            "SELECT 1",
            10,
        )
    except ErrorDeConsulta as error:
        assert "super-secreta" not in error.mensaje
    else:
        raise AssertionError("tenía que fallar")


def test_listar_columnas_lee_information_schema(monkeypatch):
    class Cursor(_Cursor):
        def __init__(self, conexion):
            self.conexion = conexion
            self.description = [
                SimpleNamespace(name="table_name"),
                SimpleNamespace(name="column_name"),
                SimpleNamespace(name="data_type"),
            ]

        def fetchmany(self, n):
            return [("partidos", "columna_nueva", "text")]

    class Conexion(_Conexion):
        def cursor(self):
            return Cursor(self)

    conexion = Conexion()
    monkeypatch.setattr(psycopg, "connect", lambda *args, **kwargs: conexion)
    filas = listar_columnas_postgres("postgresql://u:p@h:6543/postgres", ["p"])
    assert filas == [("partidos", "columna_nueva", "text")]
    # information_schema no lista vistas materializadas: club_alias se lee de pg_catalog.
    assert any("information_schema.columns" in sql and "relkind = 'm'" in sql for sql in conexion.sqls)


def test_transaction_real_no_acepta_readonly():
    """La API instalada (psycopg 3.3) rechaza el kwargs que rompía Streamlit."""
    with pytest.raises(TypeError):
        psycopg.Connection.transaction(object(), readonly=True)

    firma = inspect.signature(psycopg.Connection.transaction)
    assert list(firma.parameters) == ["self", "savepoint_name", "force_rollback"]
    # prepare_threshold sí es de connect(); connect_timeout se lo queda libpq.
    inspect.signature(psycopg.connect).bind(
        "postgresql://ole_lectura.ref:clave@pooler:6543/postgres",
        prepare_threshold=None,
        connect_timeout=15,
    )


def test_normalizar_decimal_entero_y_fecha():
    assert normalizar_valor(Decimal("4")) == 4
    assert normalizar_valor(Decimal("1.5")) == 1.5
    assert normalizar_valor(date(2026, 1, 2)) == "2026-01-02"
    assert normalizar_valor(None) is None
