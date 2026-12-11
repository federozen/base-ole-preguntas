"""Preguntas en castellano sobre la base de fútbol de Olé.

Federico escribe una pregunta, el modelo arma un SELECT, lo revisamos y lo
corremos en solo lectura. En la pantalla quedan la respuesta, la tabla
(con CSV), el SQL y un gráfico si la tabla lo banca.
"""

from __future__ import annotations

import os

import pandas as pd
import streamlit as st

from ole_preguntas.config import (
    CLAVES,
    Config,
    ConfigInvalida,
    cargar_config,
    clave_coincide,
    mezclar_fuentes,
    tapar_secretos,
)
from ole_preguntas.consulta import ErrorDeConsulta, ejecutar_en_postgres, listar_columnas_postgres
from ole_preguntas.ejemplos import EJEMPLOS
from ole_preguntas.esquema import armar_catalogo, cargar_estatico, texto_del_catalogo
from ole_preguntas.flujo import Respuesta, responder
from ole_preguntas.graficos import elegir_grafico, preparar_para_grafico
from ole_preguntas.llm import ClienteLLM
from ole_preguntas.mock import (
    borrador_simulado,
    columnas_simuladas,
    ejecutar_simulado,
    resumen_simulado,
)

HISTORIAL_MAXIMO = 30


def main() -> None:
    st.set_page_config(
        page_title="Preguntas · Base de Olé",
        page_icon="⚽",
        layout="wide",
    )
    try:
        config = _leer_config()
    except ConfigInvalida as error:
        st.title("Preguntas a la base de Olé")
        st.error(error.mensaje)
        st.markdown(
            "Copiá `.streamlit/secrets.toml.example` a `.streamlit/secrets.toml` "
            "y completalo. Los pasos están en el README."
        )
        return

    if not _ya_entro(config):
        return

    if "historial" not in st.session_state:
        st.session_state.historial = []

    catalogo, aviso, cantidad = _contexto(config)
    _barra(config, aviso, cantidad)

    st.title("Preguntas a la base de Olé")
    st.caption(
        "Escribí en castellano. Armamos un SELECT, lo corremos en solo lectura "
        "y te mostramos la respuesta, la tabla y el SQL."
    )
    if config.modo_mock:
        st.warning(
            "Estás en modo de prueba. La base y el modelo son simulados: "
            "los números no son de Olé y no sirven para publicar."
        )
    elif not config.tiene_modelo:
        st.error(
            "Falta la clave del modelo. Completá ANTHROPIC_API_KEY "
            "o OPENROUTER_API_KEY en los secretos."
        )

    panel = st.container()
    pregunta = _pregunta_nueva()
    if pregunta:
        with st.spinner("Estoy armando el SELECT y corriéndolo…"):
            respuesta = _consultar(config, catalogo, pregunta)
        st.session_state.historial.append(respuesta)
        if len(st.session_state.historial) > HISTORIAL_MAXIMO:
            st.session_state.historial = st.session_state.historial[-HISTORIAL_MAXIMO:]

    with panel:
        if not st.session_state.historial:
            st.info("Escribí una pregunta abajo, o elegí un ejemplo en la barra de la izquierda.")
        for indice, item in enumerate(st.session_state.historial):
            _mostrar(item, indice, config.limite_filas)


def _leer_config() -> Config:
    secretos: dict = {}
    try:
        secretos = {clave: st.secrets[clave] for clave in CLAVES if clave in st.secrets}
    except Exception:
        secretos = {}
    return cargar_config(mezclar_fuentes(dict(os.environ), secretos))


def _ya_entro(config: Config) -> bool:
    if not config.clave_app:
        return True
    if st.session_state.get("autenticado"):
        return True

    st.title("Preguntas a la base de Olé")
    st.write("La app está publicada. Para entrar, poné la contraseña.")
    with st.form("entrada"):
        clave = st.text_input("Contraseña", type="password")
        entro = st.form_submit_button("Entrar")
    if entro:
        if clave_coincide(clave, config.clave_app):
            st.session_state.autenticado = True
            st.rerun()
        else:
            st.error("Esa contraseña no coincide.")
    return False


def _barra(config: Config, aviso: str | None, cantidad: int) -> None:
    with st.sidebar:
        st.header("Ejemplos")
        st.caption("Tocá una y la corro.")
        for indice, ejemplo in enumerate(EJEMPLOS):
            if st.button(ejemplo, key=f"ejemplo-{indice}", use_container_width=True):
                st.session_state.pregunta_pendiente = ejemplo
        st.divider()
        if config.modo_mock:
            st.caption(f"Modo de prueba. Veo {cantidad} tablas en el esquema ole.")
        else:
            st.caption(f"Modelo: {config.modelo} ({config.proveedor}).")
            st.caption(f"Tablas del esquema ole: {cantidad}.")
        if aviso:
            st.warning(aviso)
        if st.session_state.get("historial"):
            st.divider()
            st.header("En esta sesión")
            for item in reversed(st.session_state.historial):
                st.caption(item.pregunta)
            if st.button("Limpiar las preguntas"):
                st.session_state.historial = []
                st.rerun()


def _pregunta_nueva() -> str | None:
    pendiente = st.session_state.pop("pregunta_pendiente", None)
    escrita = st.chat_input("Escribí tu pregunta sobre la base")
    texto = (escrita or pendiente or "").strip()
    return texto or None


def _contexto(config: Config) -> tuple[str, str | None, int]:
    estatico = cargar_estatico()
    aviso = None
    if config.modo_mock:
        vivas = columnas_simuladas()
    else:
        vivas, aviso = _columnas_vivas(config)
    catalogo = armar_catalogo(estatico, vivas)
    return texto_del_catalogo(catalogo), aviso, catalogo.cantidad


def _columnas_vivas(config: Config) -> tuple[list | None, str | None]:
    import time

    ahora = time.time()
    fallo = st.session_state.get("fallo_esquema")
    if fallo and ahora - fallo["cuando"] < 60:
        return None, fallo["mensaje"]
    try:
        return _columnas_cacheadas(config.database_url), None
    except Exception as error:
        mensaje = (
            "No pude refrescar las columnas desde la base. Sigo con schema.json. "
            + tapar_secretos(str(getattr(error, "mensaje", error)), config.secretos())
        )
        st.session_state.fallo_esquema = {"cuando": ahora, "mensaje": mensaje}
        try:
            _columnas_cacheadas.clear()
        except Exception:
            pass
        return None, mensaje


@st.cache_data(ttl=600, show_spinner=False)
def _columnas_cacheadas(url: str) -> list[tuple[str, str, str]]:
    # La url va de argumento para que el cache se invalide si cambia la cadena.
    # No la mostramos en ningún lado.
    return listar_columnas_postgres(url)


def _consultar(config: Config, catalogo: str, pregunta: str) -> Respuesta:
    if config.modo_mock:
        return responder(
            pregunta,
            catalogo,
            pedir_sql=borrador_simulado,
            corregir_sql=lambda pregunta, catalogo, sql, error: borrador_simulado(pregunta, catalogo),
            resumir=resumen_simulado,
            ejecutar=ejecutar_simulado,
            limite=config.limite_filas,
        )

    cliente = ClienteLLM(config)

    def ejecutar(sql: str):
        try:
            return ejecutar_en_postgres(config.database_url, sql, config.limite_filas, config.secretos())
        except ErrorDeConsulta:
            raise
        except Exception as error:
            raise ErrorDeConsulta(tapar_secretos(str(error), config.secretos())) from error

    return responder(
        pregunta,
        catalogo,
        pedir_sql=cliente.pedir_sql,
        corregir_sql=cliente.corregir_sql,
        resumir=cliente.resumir,
        ejecutar=ejecutar,
        limite=config.limite_filas,
    )


def _mostrar(item: Respuesta, indice: int, limite: int) -> None:
    with st.chat_message("user"):
        st.write(item.pregunta)
    with st.chat_message("assistant"):
        if item.sql is None and item.aclaracion and item.texto == item.aclaracion:
            st.write(item.texto)
        else:
            if item.aclaracion and item.sql:
                st.caption(item.aclaracion)
            st.write(item.texto)

        if item.intento == 2 and not item.error:
            st.caption("La primera versión del SQL falló y se corrigió una vez.")

        if item.columnas:
            df = _dataframe(item.columnas, item.filas)
            st.dataframe(df, use_container_width=True, hide_index=True)
            st.download_button(
                "Bajar CSV",
                data=df.to_csv(index=False).encode("utf-8-sig"),
                file_name="ole-consulta.csv",
                mime="text/csv",
                key=f"csv-{indice}",
            )
            _grafico(df, item)

        if item.sql:
            titulo = "SQL que se usó" if not item.error else "SQL que no llegó a correr"
            with st.expander(titulo):
                st.code(item.sql, language="sql")
                st.caption(f"Como máximo traemos {limite} filas.")
        elif item.error:
            st.caption(item.error)


def _grafico(df: pd.DataFrame, item: Respuesta) -> None:
    tipo, eje_x, eje_y = elegir_grafico(df, item.grafico, item.eje_x, item.eje_y)
    if tipo == "ninguno" or not eje_x or not eje_y:
        return
    datos = preparar_para_grafico(df)
    st.caption("Gráfico automático")
    try:
        if tipo == "lineas":
            st.line_chart(datos, x=eje_x, y=eje_y)
        else:
            st.bar_chart(datos, x=eje_x, y=eje_y)
    except Exception:
        st.caption("Con esta tabla no cerró un gráfico.")


def _dataframe(columnas: list[str], filas: list[list]) -> pd.DataFrame:
    usados: dict[str, int] = {}
    nombres = []
    for nombre in columnas:
        cuenta = usados.get(nombre, 0) + 1
        usados[nombre] = cuenta
        nombres.append(nombre if cuenta == 1 else f"{nombre}_{cuenta}")
    return pd.DataFrame(filas, columns=nombres)


main()
