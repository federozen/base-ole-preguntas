"""Corre lecturas contra Postgres, en una transacción de solo lectura.

La cadena llega por secretos y entra al pooler de Supabase (puerto 6543,
modo transacción, usuario ole_lectura.<project-ref>). Ese modo no banca
prepared statements con nombre: por eso la conexión se abre con
prepare_threshold=None. El pooler en modo transacción no guarda
parámetros de sesión, así que el solo lectura va en el BEGIN (con
``read_only = True``, que es lo que entiende psycopg 3) y el
statement_timeout se reafirma con SET LOCAL adentro de esa transacción.
El rol igual trae los dos defaults.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from ole_preguntas.config import con_ssl, tapar_secretos

# La app la corre aparte del SQL del modelo: el validador no deja leer
# information_schema ni pg_catalog, y esta sí, porque es nuestra y está fija.
# information_schema.columns no lista las vistas materializadas. club_alias
# es una: sin el UNION, el catálogo vivo la marcaría como ausente.
SQL_COLUMNAS = """
SELECT table_name, column_name, data_type
FROM (
  SELECT table_name, column_name, data_type, ordinal_position
  FROM information_schema.columns
  WHERE table_schema = 'ole'
  UNION ALL
  SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod), a.attnum
  FROM pg_catalog.pg_attribute AS a
  JOIN pg_catalog.pg_class AS c ON c.oid = a.attrelid
  JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
  WHERE n.nspname = 'ole'
    AND c.relkind = 'm'
    AND a.attnum > 0
    AND NOT a.attisdropped
) AS columnas
ORDER BY table_name, ordinal_position
"""

TOPE_COLUMNAS = 20000
# El rol ole_lectura ya trae 15s. Lo reafirmamos en la transacción por si
# el pooler no arrastra el default. SET LOCAL vale dentro de un BEGIN READ ONLY.
STATEMENT_TIMEOUT = "15s"


class ErrorDeConsulta(Exception):
    """Postgres rechazó la consulta, o no devolvió filas. El mensaje ya está limpio de secretos."""

    def __init__(self, mensaje: str, sql: str | None = None) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.sql = sql


@dataclass
class ResultadoTabla:
    columnas: list[str]
    filas: list[list]


def listar_columnas_postgres(url: str, secretos: list[str] | None = None) -> list[tuple[str, str, str]]:
    """Lee las columnas del esquema ole. Tira ErrorDeConsulta si la base no responde."""
    resultado = ejecutar_en_postgres(url, SQL_COLUMNAS, TOPE_COLUMNAS, secretos or _secretos_de_url(url))
    filas = []
    for fila in resultado.filas:
        if len(fila) < 3:
            continue
        filas.append((str(fila[0]), str(fila[1]), str(fila[2])))
    return filas


def ejecutar_en_postgres(
    url: str,
    sql: str,
    tope_filas: int,
    secretos: list[str] | None = None,
) -> ResultadoTabla:
    """Abre una conexión, corre el SELECT en solo lectura y la cierra."""
    tapar = secretos if secretos is not None else _secretos_de_url(url)
    try:
        import psycopg
    except ImportError as error:
        raise ErrorDeConsulta(
            "Falta el paquete psycopg. Instalá las dependencias con pip install -r requirements.txt."
        ) from error

    try:
        conexion = psycopg.connect(
            con_ssl(url),
            prepare_threshold=None,
            connect_timeout=15,
        )
    except Exception as error:
        raise ErrorDeConsulta("No pude conectar con la base. " + _mensaje(error, tapar)) from error

    try:
        with conexion:
            # psycopg 3 no acepta transaction(readonly=...). Este flag arma
            # el BEGIN READ ONLY de la transacción que empieza abajo.
            conexion.read_only = True
            with conexion.transaction():
                with conexion.cursor() as cursor:
                    cursor.execute(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT}'")
                    cursor.execute(sql)
                    if cursor.description is None:
                        raise ErrorDeConsulta("La consulta no devolvió una tabla.")
                    columnas = [columna.name for columna in cursor.description]
                    crudas = cursor.fetchmany(tope_filas)
    except ErrorDeConsulta:
        raise
    except Exception as error:
        raise ErrorDeConsulta(_mensaje(error, tapar)) from error
    finally:
        conexion.close()

    return ResultadoTabla(
        columnas=columnas,
        filas=[[normalizar_valor(valor) for valor in fila] for fila in crudas],
    )


def normalizar_valor(valor: object) -> object:
    """Deja los valores listos para la tabla, el CSV y el resumen."""
    if valor is None or isinstance(valor, (str, int, float, bool)):
        return valor
    if isinstance(valor, Decimal):
        if valor == valor.to_integral_value():
            return int(valor)
        return float(valor)
    if isinstance(valor, datetime):
        return valor.isoformat(sep=" ", timespec="minutes")
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, bytes):
        return valor.decode("utf-8", errors="replace")
    return str(valor)


def _mensaje(error: Exception, secretos: list[str]) -> str:
    diag = getattr(error, "diag", None)
    primario = getattr(diag, "message_primary", None) if diag else None
    texto = primario or str(error)
    texto = " ".join(texto.split())
    if len(texto) > 500:
        texto = texto[:500] + "…"
    return tapar_secretos(texto, secretos)


def _secretos_de_url(url: str) -> list[str]:
    from ole_preguntas.config import contrasena_de_la_url

    secretos = []
    clave = contrasena_de_la_url(url)
    if clave:
        secretos.append(clave)
    if url:
        secretos.append(url)
    return secretos
