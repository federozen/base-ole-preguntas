"""Corre la evaluación y muestra el scorecard.

Uso, desde la raíz del repo::

    python -m eval.correr
    python -m eval.correr --solo-referencia
    python -m eval.correr --id 01-boca-river-totales
    python -m eval.correr --categoria rachas

Lee los mismos secretos que la app: variables de entorno y, si existe,
``.streamlit/secrets.toml``. No imprime la cadena ni las claves.

Sin ``DATABASE_URL`` (o con el valor ``mock``) no toca nada y sale con
código 0, después de decir qué falta. Lo mismo si falta la clave del
modelo, salvo en ``--solo-referencia``, que solo necesita la base.

El código de salida es 0 si todo pasa o si se salteó por secretos, 1 si
alguna pregunta no dio la respuesta esperada, y 2 si no se pudo conectar
o el archivo de evaluación está mal.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import yaml

from eval.comparar import REGLAS, deriva, puntuar
from ole_preguntas.config import ConfigInvalida, cargar_config, mezclar_fuentes
from ole_preguntas.consulta import ErrorDeConsulta, ejecutar_en_postgres
from ole_preguntas.esquema import armar_catalogo, cargar_estatico, texto_del_catalogo
from ole_preguntas.flujo import responder
from ole_preguntas.llm import ClienteLLM
from ole_preguntas.validador_sql import validar_sql

RAIZ = Path(__file__).resolve().parent.parent
RUTA_PREGUNTAS = Path(__file__).resolve().parent / "preguntas.yaml"
RUTA_SECRETOS = RAIZ / ".streamlit" / "secrets.toml"
TOPE_SQL = 8000
TOPE_FILAS_EN_FALLO = 12


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        preguntas = cargar_preguntas(Path(args.archivo) if args.archivo else RUTA_PREGUNTAS)
    except (OSError, yaml.YAMLError, ValueError) as error:
        print(f"No pude leer el archivo de evaluación. {error}", file=sys.stderr)
        return 2

    preguntas = _filtrar(preguntas, args.id, args.categoria)
    if not preguntas:
        print("Ninguna pregunta coincide con el filtro.")
        return 2
    if args.listar:
        for pregunta in preguntas:
            print(f"{pregunta['id']}\t{pregunta['categoria']}\t{pregunta['pregunta']}")
        return 0

    try:
        config = _config()
    except ConfigInvalida as error:
        print(
            "SALTEADO. "
            f"{error.mensaje} "
            "En la máquina, los secretos van en el entorno o en .streamlit/secrets.toml. "
            "En GitHub van en Settings, Secrets and variables, Actions, "
            "con los mismos nombres que usa la app. "
            "Sin eso no hay nota: no es un fallo del modelo."
        )
        return 0

    faltan = _secretos_que_faltan(config, args.solo_referencia)
    if faltan:
        cuales = ", ".join(faltan)
        print(
            "SALTEADO. Faltan secretos para correr la evaluación: "
            f"{cuales}. "
            "Cargalos en el entorno o en .streamlit/secrets.toml. "
            "En GitHub van en Settings, Secrets and variables, Actions, "
            "con los mismos nombres que usa la app. "
            "Sin eso no hay nota: no es un fallo del modelo."
        )
        return 0

    if args.solo_referencia:
        return _correr_referencia(preguntas, config)

    try:
        catalogo = _catalogo(config)
    except ErrorDeConsulta as error:
        print(
            "No pude refrescar el catálogo desde la base. Sigo con schema.json. "
            + error.mensaje,
            file=sys.stderr,
        )
        catalogo = texto_del_catalogo(armar_catalogo(cargar_estatico(), None))
    return _correr_modelo(preguntas, config, catalogo, args.sin_resumen)


def cargar_preguntas(ruta: Path | None = None) -> list[dict]:
    archivo = ruta or RUTA_PREGUNTAS
    data = yaml.safe_load(archivo.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("preguntas"), list):
        raise ValueError("El archivo tiene que tener una lista preguntas.")
    preguntas = data["preguntas"]
    ids = [pregunta.get("id") for pregunta in preguntas]
    if len(ids) != len(set(ids)):
        raise ValueError("Hay ids repetidos.")
    for pregunta in preguntas:
        _exigir(pregunta)
    return preguntas


def _exigir(pregunta: dict) -> None:
    for clave in ("id", "categoria", "pregunta", "sql", "comparacion", "esperado"):
        if clave not in pregunta:
            raise ValueError(f"A la pregunta le falta {clave}.")
    if pregunta["comparacion"] not in REGLAS:
        raise ValueError(f"{pregunta['id']} tiene una regla que no conozco.")
    if pregunta["comparacion"] == "tolerancia" and "tolerancia" not in pregunta:
        raise ValueError(f"{pregunta['id']} pide tolerancia y no dice el margen.")
    esperado = pregunta["esperado"]
    if not isinstance(esperado, dict) or "filas" not in esperado or "columnas" not in esperado:
        raise ValueError(f"{pregunta['id']} no tiene columnas y filas esperadas.")
    if not esperado["filas"]:
        raise ValueError(f"{pregunta['id']} tiene la respuesta vacía.")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Evalúa las preguntas de la base de Olé y muestra el scorecard."
    )
    parser.add_argument("--solo-referencia", action="store_true",
                        help="Solo vuelve a correr el SQL de referencia, para ver si la base se movió.")
    parser.add_argument("--sin-resumen", action="store_true",
                        help="No llama al modelo para el texto. Igual puntúa la tabla.")
    parser.add_argument("--id", action="append", default=[],
                        help="Corre solo esta pregunta. Se puede repetir.")
    parser.add_argument("--categoria", action="append", default=[],
                        help="Corre solo esta categoría. Se puede repetir.")
    parser.add_argument("--listar", action="store_true", help="Lista las preguntas y no llama a nadie.")
    parser.add_argument("--archivo", default="", help="Otro YAML, si no querés el de eval/.")
    return parser


def _filtrar(preguntas: list[dict], ids: list[str], categorias: list[str]) -> list[dict]:
    if ids:
        pedidos = set(ids)
        preguntas = [pregunta for pregunta in preguntas if pregunta["id"] in pedidos]
    if categorias:
        pedidas = set(categorias)
        preguntas = [pregunta for pregunta in preguntas if pregunta["categoria"] in pedidas]
    return preguntas


def _config():
    return cargar_config(mezclar_fuentes(dict(os.environ), _secretos_locales()))


def _secretos_locales() -> dict:
    if not RUTA_SECRETOS.exists():
        return {}
    try:
        import tomllib
    except ModuleNotFoundError:
        return {}
    try:
        data = tomllib.loads(RUTA_SECRETOS.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def _secretos_que_faltan(config, solo_referencia: bool) -> list[str]:
    faltan = []
    url = (config.database_url or "").strip().lower()
    if config.modo_mock or url in {"", "mock", "mock://"}:
        faltan.append("DATABASE_URL (sin MODO_MOCK)")
    if solo_referencia:
        return faltan
    if url in {"", "mock", "mock://"} or config.modo_mock:
        return faltan
    if not config.tiene_modelo:
        if config.proveedor == "openrouter":
            faltan.append("OPENROUTER_API_KEY")
        else:
            faltan.append("ANTHROPIC_API_KEY")
    return faltan


def _catalogo(config) -> str:
    estatico = cargar_estatico()
    try:
        vivas = listar_columnas(config)
    except ErrorDeConsulta:
        raise
    return texto_del_catalogo(armar_catalogo(estatico, vivas))


def listar_columnas(config):
    from ole_preguntas.consulta import listar_columnas_postgres

    return listar_columnas_postgres(config.database_url, config.secretos())


def _ejecutar(config, sql: str):
    return ejecutar_en_postgres(config.database_url, sql, config.limite_filas, config.secretos())


def _correr_referencia(preguntas: list[dict], config) -> int:
    fallos = []
    for indice, pregunta in enumerate(preguntas, start=1):
        try:
            sql = validar_sql(pregunta["sql"], config.limite_filas)
            tabla = _ejecutar(config, sql)
        except ErrorDeConsulta as error:
            if _es_conexion(error.mensaje):
                print(f"No pude conectar con la base. {error.mensaje}", file=sys.stderr)
                return 2
            fallos.append((pregunta, None, [], error.mensaje))
            print(f"[{indice}/{len(preguntas)}] DERIVA {pregunta['id']}", flush=True)
            continue
        except Exception as error:
            fallos.append((pregunta, None, [], str(error)))
            print(f"[{indice}/{len(preguntas)}] DERIVA {pregunta['id']}", flush=True)
            continue
        veredicto = deriva(pregunta, tabla.columnas, tabla.filas)
        if veredicto.ok:
            print(f"[{indice}/{len(preguntas)}] OK {pregunta['id']}", flush=True)
        else:
            fallos.append((pregunta, tabla.columnas, tabla.filas, veredicto.detalle))
            print(f"[{indice}/{len(preguntas)}] DERIVA {pregunta['id']}", flush=True)
    _scorecard(preguntas, fallos, titulo="Deriva de la referencia")
    return 1 if fallos else 0


def _correr_modelo(preguntas: list[dict], config, catalogo: str, sin_resumen: bool) -> int:
    cliente = ClienteLLM(config)

    def ejecutar(sql: str):
        try:
            return _ejecutar(config, sql)
        except ErrorDeConsulta:
            raise
        except Exception as error:
            raise ErrorDeConsulta(str(error)) from error

    def resumir(pregunta, sql, tabla):
        if sin_resumen:
            return f"La consulta trajo {len(tabla.filas)} filas."
        return cliente.resumir(pregunta, sql, tabla)

    fallos = []
    for indice, pregunta in enumerate(preguntas, start=1):
        try:
            respuesta = responder(
                pregunta["pregunta"],
                catalogo,
                pedir_sql=cliente.pedir_sql,
                corregir_sql=cliente.corregir_sql,
                resumir=resumir,
                ejecutar=ejecutar,
                limite=config.limite_filas,
            )
        except ErrorDeConsulta as error:
            if _es_conexion(error.mensaje):
                print(f"No pude conectar con la base. {error.mensaje}", file=sys.stderr)
                return 2
            fallos.append(_fallo_de_excepcion(pregunta, error.mensaje))
            print(f"[{indice}/{len(preguntas)}] FALLO {pregunta['id']}", flush=True)
            continue
        if respuesta.error or not respuesta.columnas and not respuesta.filas:
            veredicto_ok = False
            detalle = respuesta.error or respuesta.texto or "La consulta no trajo una tabla."
            if respuesta.filas:
                veredicto = puntuar(pregunta, respuesta.columnas, respuesta.filas)
                veredicto_ok = veredicto.ok
                detalle = veredicto.detalle
            if not veredicto_ok:
                fallos.append(
                    {
                        "pregunta": pregunta,
                        "detalle": detalle,
                        "sql": respuesta.sql,
                        "columnas": respuesta.columnas,
                        "filas": respuesta.filas,
                        "texto": respuesta.texto,
                    }
                )
                print(f"[{indice}/{len(preguntas)}] FALLO {pregunta['id']}", flush=True)
                continue
        else:
            veredicto = puntuar(pregunta, respuesta.columnas, respuesta.filas)
            if not veredicto.ok:
                fallos.append(
                    {
                        "pregunta": pregunta,
                        "detalle": veredicto.detalle,
                        "sql": respuesta.sql,
                        "columnas": respuesta.columnas,
                        "filas": respuesta.filas,
                        "texto": respuesta.texto,
                    }
                )
                print(f"[{indice}/{len(preguntas)}] FALLO {pregunta['id']}", flush=True)
                continue
        print(f"[{indice}/{len(preguntas)}] OK {pregunta['id']}", flush=True)

    _scorecard_modelo(preguntas, fallos)
    return 1 if fallos else 0


def _fallo_de_excepcion(pregunta: dict, mensaje: str) -> dict:
    return {
        "pregunta": pregunta,
        "detalle": mensaje,
        "sql": None,
        "columnas": [],
        "filas": [],
        "texto": "",
    }


def _es_conexion(mensaje: str) -> bool:
    return "No pude conectar" in (mensaje or "")


def _scorecard(preguntas: list[dict], fallos: list[tuple], titulo: str) -> None:
    total = len(preguntas)
    mal = len(fallos)
    bien = total - mal
    print()
    print(f"{titulo}: {bien}/{total}")
    if not fallos:
        print("La foto sigue igual.")
        return
    print("Se movieron:")
    for pregunta, columnas, filas, detalle in fallos:
        print(f"- {pregunta['id']} ({pregunta['categoria']}): {detalle}")
        if columnas:
            print(f"  columnas: {', '.join(str(c) for c in columnas)}")
        if filas:
            for fila in filas[:TOPE_FILAS_EN_FALLO]:
                print(f"  {fila}")


def _scorecard_modelo(preguntas: list[dict], fallos: list[dict]) -> None:
    total = len(preguntas)
    ids_mal = {item["pregunta"]["id"] for item in fallos}
    bien = total - len(ids_mal)
    por_categoria: dict[str, list[bool]] = {}
    for pregunta in preguntas:
        por_categoria.setdefault(pregunta["categoria"], []).append(pregunta["id"] not in ids_mal)

    lineas = [
        f"Scorecard: {bien}/{total} ({_porcentaje(bien, total)})",
        "",
        "Por categoría:",
    ]
    for categoria in por_categoria:
        resultados = por_categoria[categoria]
        aciertos = sum(1 for ok in resultados if ok)
        lineas.append(
            f"  {categoria:<18} {aciertos}/{len(resultados)} ({_porcentaje(aciertos, len(resultados))})"
        )
    if fallos:
        lineas.append("")
        lineas.append("Fallos:")
        for item in fallos:
            pregunta = item["pregunta"]
            lineas.append(f"- {pregunta['id']} [{pregunta['categoria']}] regla {pregunta['comparacion']}")
            lineas.append(f"  pregunta: {pregunta['pregunta']}")
            lineas.append(f"  detalle: {item['detalle']}")
            lineas.append(f"  esperado: {pregunta['esperado']['filas']}")
            if item["columnas"] or item["filas"]:
                lineas.append(f"  columnas: {item['columnas']}")
                for fila in item["filas"][:TOPE_FILAS_EN_FALLO]:
                    lineas.append(f"  fila: {fila}")
            sql = item["sql"] or "(el modelo no llegó a un SQL)"
            if len(sql) > TOPE_SQL:
                sql = sql[:TOPE_SQL] + "…"
            lineas.append("  SQL generado:")
            for linea in sql.splitlines() or [sql]:
                lineas.append(f"    {linea}")
    else:
        lineas.append("")
        lineas.append("Ninguna pregunta falló.")

    texto = "\n".join(lineas)
    print()
    print(texto)
    _resumen_github(texto)


def _porcentaje(bien: int, total: int) -> str:
    if total == 0:
        return "0%"
    return f"{bien / total:.1%}"


def _resumen_github(texto: str) -> None:
    ruta = os.environ.get("GITHUB_STEP_SUMMARY")
    if not ruta:
        return
    try:
        with open(ruta, "a", encoding="utf-8") as salida:
            salida.write("## Evaluación de preguntas\n\n```\n")
            salida.write(texto)
            salida.write("\n```\n")
    except OSError:
        return


if __name__ == "__main__":
    sys.exit(main())
