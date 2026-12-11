"""Deja pasar una sola lectura y le pone un tope de filas.

El modelo escribe el SQL. Antes de mandarlo a Postgres lo parseamos con
sqlglot (dialecto postgres) y nos quedamos solo con un SELECT, o con un
WITH que termina en SELECT, UNION, INTERSECT o EXCEPT. Lo que sale de
acá es el texto que se ejecuta: no corremos el string crudo del modelo.

El rol ``ole_lectura`` ya es de solo lectura y tiene un statement_timeout
de 15 segundos. Igual rechazamos escrituras, otros esquemas y funciones
que sirven para leer el disco o cambiar la sesión, porque un error del
modelo no tiene que apoyarse solo en los permisos.
"""

from __future__ import annotations

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

ESQUEMA = "ole"

# Funciones que, aun dentro de un SELECT, escriben, bloquean o leen el sistema.
FUNCIONES_PROHIBIDAS = frozenset(
    {
        "pg_sleep",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_write_file",
        "lo_import",
        "lo_export",
        "lo_unlink",
        "lo_from_bytea",
        "dblink",
        "dblink_exec",
        "dblink_connect",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_rotate_logfile",
        "set_config",
        "nextval",
        "setval",
        "pg_advisory_lock",
        "pg_advisory_lock_shared",
        "pg_advisory_xact_lock",
        "pg_read_server_files",
    }
)

_RAICES_DE_LECTURA = tuple(
    clase
    for clase in (
        exp.Select,
        exp.Union,
        getattr(exp, "Intersect", None),
        getattr(exp, "Except", None),
    )
    if clase is not None
)

_NOMBRES_PROHIBIDOS = (
    "Insert",
    "Update",
    "Delete",
    "Drop",
    "Create",
    "Alter",
    "Command",
    "Into",
    "Copy",
    "Grant",
    "Revoke",
    "Merge",
    "TruncateTable",
    "Transaction",
    "Commit",
    "Rollback",
    "Set",
    "Use",
    "Analyze",
    "Pragma",
    "Kill",
    "Describe",
    "Lock",
)


def _clases_prohibidas() -> tuple[type, ...]:
    clases = []
    for nombre in _NOMBRES_PROHIBIDOS:
        clase = getattr(exp, nombre, None)
        if clase is not None:
            clases.append(clase)
    return tuple(clases)


_PROHIBIDAS = _clases_prohibidas()


class ErrorDeSql(Exception):
    """El SQL no se puede correr. ``mensaje`` se lo mostramos al modelo y a Federico."""

    def __init__(self, mensaje: str) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje


def validar_sql(sql: str, limite: int = 1000) -> str:
    """Devuelve un único SELECT con LIMIT, o tira ``ErrorDeSql``.

    Si la consulta ya trae un LIMIT más chico, lo respetamos. Si pide más
    filas que ``limite``, o el límite no es un número, lo bajamos. El tope
    se aplica a la consulta de afuera: un COUNT sigue viendo todas las filas
    que hagan falta, y el resultado que vuelve a la app queda acotado.
    """
    if limite < 1:
        raise ErrorDeSql("El tope de filas tiene que ser mayor a cero.")
    texto = _limpiar(sql)
    if not texto:
        raise ErrorDeSql("La consulta llegó vacía.")

    try:
        arboles = sqlglot.parse(texto, dialect="postgres")
    except ParseError as error:
        raise ErrorDeSql(f"No pude leer el SQL: {error}") from error

    sentencias = [
        arbol
        for arbol in arboles
        if arbol is not None and type(arbol).__name__ != "Semicolon"
    ]
    if len(sentencias) != 1:
        raise ErrorDeSql(
            "Solo acepto una sentencia. "
            f"Llegaron {len(sentencias)}."
        )

    arbol = sentencias[0]
    if not isinstance(arbol, _RAICES_DE_LECTURA):
        raise ErrorDeSql(
            "Solo se permite un SELECT o un WITH ... SELECT "
            f"(también UNION, INTERSECT o EXCEPT). Llegó un {type(arbol).__name__}."
        )

    _revisar_nodos(arbol)
    _poner_tope(arbol, limite)

    try:
        salida = arbol.sql(dialect="postgres")
    except Exception as error:  # sqlglot a veces falla al reescribir
        raise ErrorDeSql(f"No pude dejar el SQL listo para correr: {error}") from error

    # Volvemos a mirar lo que realmente se va a ejecutar, no el texto original.
    return _confirmar_salida(salida, limite)


def _limpiar(sql: str) -> str:
    if not isinstance(sql, str):
        return ""
    texto = sql.strip()
    if texto.startswith("```"):
        lineas = texto.splitlines()
        if lineas and lineas[0].startswith("```"):
            lineas = lineas[1:]
        if lineas and lineas[-1].strip().startswith("```"):
            lineas = lineas[:-1]
        texto = "\n".join(lineas).strip()
    return texto.rstrip().rstrip(";").strip()


def _revisar_nodos(arbol: exp.Expression) -> None:
    for nodo in arbol.walk():
        if isinstance(nodo, exp.Query) and nodo.args.get("locks"):
            raise ErrorDeSql("No se permite bloquear filas (FOR UPDATE o FOR SHARE).")
        if isinstance(nodo, exp.Into):
            raise ErrorDeSql("No se permite SELECT INTO ni crear tablas con la consulta.")
        if isinstance(nodo, _PROHIBIDAS):
            raise ErrorDeSql(
                f"No se permite {type(nodo).__name__.upper()} dentro de la consulta. "
                "Solo lecturas."
            )
        if isinstance(nodo, exp.Table):
            _revisar_tabla(nodo)
        if isinstance(nodo, exp.Func):
            _revisar_funcion(nodo)


def _revisar_tabla(tabla: exp.Table) -> None:
    nombre = (tabla.name or "").strip('"')
    if not nombre:
        # Un FROM de función (por ejemplo generate_series) no trae tabla.
        return
    esquema = (tabla.db or "").strip('"').lower()
    catalogo = (tabla.catalog or "").strip('"').lower()
    if catalogo and catalogo != "postgres":
        raise ErrorDeSql(
            f"No se permite leer el catálogo «{catalogo}». La base de Olé está en el esquema ole."
        )
    if esquema and esquema != ESQUEMA:
        raise ErrorDeSql(
            f"Solo se puede leer el esquema ole. Apareció {esquema}.{nombre}."
        )


def _revisar_funcion(funcion: exp.Func) -> None:
    if isinstance(funcion, exp.Anonymous):
        this = funcion.args.get("this")
        if isinstance(this, str):
            nombre = this.lower()
        elif isinstance(this, exp.Expression) and getattr(this, "name", None):
            nombre = this.name.lower()
        else:
            nombre = str(this or "").lower()
    else:
        nombre = (funcion.sql_name() or "").lower()
    if nombre in FUNCIONES_PROHIBIDAS:
        raise ErrorDeSql(f"La función {nombre} no está permitida.")


def _entero_de_limite(nodo: exp.Expression | None) -> int | None:
    if nodo is None:
        return None
    if isinstance(nodo, exp.Fetch):
        expr = nodo.args.get("count")
    elif isinstance(nodo, exp.Limit):
        expr = nodo.args.get("expression")
    else:
        return None
    if isinstance(expr, exp.Literal) and not expr.is_string:
        try:
            return int(expr.this)
        except (TypeError, ValueError):
            return None
    return None


def _poner_tope(arbol: exp.Expression, limite: int) -> None:
    """Baja los LIMIT demasiado altos y le pone uno a la consulta de afuera."""
    for nodo in arbol.walk():
        if not isinstance(nodo, exp.Query):
            continue
        actual = nodo.args.get("limit")
        if actual is None:
            continue
        valor = _entero_de_limite(actual)
        if valor is not None and 0 <= valor <= limite:
            continue
        nodo.set("limit", exp.Limit(expression=exp.Literal.number(limite)))

    if arbol.args.get("limit") is None:
        arbol.set("limit", exp.Limit(expression=exp.Literal.number(limite)))


def _confirmar_salida(salida: str, limite: int) -> str:
    try:
        arboles = sqlglot.parse(salida, dialect="postgres")
    except ParseError as error:
        raise ErrorDeSql(f"El SQL revisado no se pudo volver a leer: {error}") from error
    sentencias = [
        arbol
        for arbol in arboles
        if arbol is not None and type(arbol).__name__ != "Semicolon"
    ]
    if len(sentencias) != 1 or not isinstance(sentencias[0], _RAICES_DE_LECTURA):
        raise ErrorDeSql("El SQL revisado no quedó en una sola lectura.")
    _revisar_nodos(sentencias[0])
    valor = _entero_de_limite(sentencias[0].args.get("limit"))
    if valor is None or valor > limite:
        raise ErrorDeSql("No pude asegurar el tope de filas de la consulta.")
    return salida
