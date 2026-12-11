"""Llama al modelo para que escriba el SQL y, después, el resumen.

Por defecto es Anthropic, Claude Sonnet (el id vigente es claude-sonnet-5-5,
configurable con LLM_MODEL). La alternativa es OpenRouter, con la API
compatible con OpenAI.

En Sonnet 5.5 no se mandan temperature, top_p ni top_k: la API los rechaza.
Tampoco se rellena la respuesta del asistente. El esfuerzo va en
output_config y el JSON sale por structured outputs. El bloque de
pensamiento, si viene, se ignora: leemos solo el bloque de texto.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import httpx

from ole_preguntas.config import PROVEEDOR_OPENROUTER, Config, tapar_secretos
from ole_preguntas.consulta import ResultadoTabla
from ole_preguntas.prompt import (
    ESQUEMA_RESPUESTA,
    ESQUEMA_SQL,
    prompt_del_resumen,
    prompt_del_sistema,
)

URL_ANTHROPIC = "https://api.anthropic.com/v1/messages"
URL_OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
VERSION_ANTHROPIC = "2023-06-01"
TIMEOUT = 90.0


class ErrorDeModelo(Exception):
    def __init__(self, mensaje: str) -> None:
        super().__init__(mensaje)
        self.mensaje = mensaje


@dataclass
class BorradorSql:
    sql: str
    aclaracion: str
    grafico: str
    eje_x: str
    eje_y: str


class ClienteLLM:
    def __init__(self, config: Config, cliente_http: httpx.Client | None = None) -> None:
        self.config = config
        self._cliente = cliente_http

    def pedir_sql(self, pregunta: str, catalogo: str) -> BorradorSql:
        sistema = prompt_del_sistema(catalogo, self.config.limite_filas)
        usuario = (
            "Pregunta de Federico:\n"
            f"{pregunta.strip()}\n\n"
            "Devolvé el JSON con el SQL. Si la base no alcanza, sql va vacío "
            "y aclaracion explica qué falta. No inventes datos."
        )
        texto = self._completar(sistema, usuario, ESQUEMA_SQL, max_tokens=8000)
        return parsear_borrador(texto)

    def corregir_sql(self, pregunta: str, catalogo: str, sql: str, error: str) -> BorradorSql:
        sistema = prompt_del_sistema(catalogo, self.config.limite_filas)
        usuario = (
            "La pregunta era:\n"
            f"{pregunta.strip()}\n\n"
            "El SQL que armaste:\n"
            f"{sql}\n\n"
            "Al correrlo, el control o Postgres contestó:\n"
            f"{error}\n\n"
            "Corregí el SQL y devolvé el JSON. Si no se puede salvar con estas "
            "tablas, dejá sql vacío y explicalo en aclaracion. No inventes datos."
        )
        texto = self._completar(sistema, usuario, ESQUEMA_SQL, max_tokens=8000)
        return parsear_borrador(texto)

    def resumir(self, pregunta: str, sql: str, tabla: ResultadoTabla) -> str:
        usuario = prompt_del_resumen(pregunta, sql, tabla.columnas, tabla.filas, len(tabla.filas))
        sistema = (
            "Resumís el resultado de una consulta para Federico Rozenbaum, de Olé. "
            "Devolvé solo el JSON con la clave respuesta. "
            "Español rioplatense, de vos. No inventes nada que no esté en las filas."
        )
        texto = self._completar(sistema, usuario, ESQUEMA_RESPUESTA, max_tokens=2000)
        datos = _cargar_json(texto)
        respuesta = str(datos.get("respuesta") or "").strip()
        if not respuesta:
            raise ErrorDeModelo("El modelo no escribió el resumen.")
        return respuesta

    def _completar(self, sistema: str, usuario: str, esquema: dict, max_tokens: int) -> str:
        if self.config.proveedor == PROVEEDOR_OPENROUTER:
            return self._openrouter(sistema, usuario, max_tokens)
        return self._anthropic(sistema, usuario, esquema, max_tokens)

    def _anthropic(self, sistema: str, usuario: str, esquema: dict, max_tokens: int) -> str:
        if not self.config.anthropic_api_key:
            raise ErrorDeModelo(
                "Falta ANTHROPIC_API_KEY en los secretos. Sin esa clave no puedo armar el SQL."
            )
        cuerpo = {
            "model": self.config.modelo,
            "max_tokens": max_tokens,
            "system": sistema,
            "messages": [{"role": "user", "content": usuario}],
            "output_config": {
                "effort": self.config.esfuerzo,
                "format": {"type": "json_schema", "schema": esquema},
            },
        }
        payload = self._post(
            URL_ANTHROPIC,
            {
                "x-api-key": self.config.anthropic_api_key,
                "anthropic-version": VERSION_ANTHROPIC,
                "content-type": "application/json",
            },
            cuerpo,
        )
        if payload.get("stop_reason") == "max_tokens":
            raise ErrorDeModelo(
                "La respuesta del modelo se cortó antes de terminar. Probá de nuevo con una pregunta más concreta."
            )
        if payload.get("stop_reason") == "refusal":
            raise ErrorDeModelo("El modelo se negó a responder esta pregunta.")
        return _texto_anthropic(payload)

    def _openrouter(self, sistema: str, usuario: str, max_tokens: int) -> str:
        if not self.config.openrouter_api_key:
            raise ErrorDeModelo(
                "Falta OPENROUTER_API_KEY en los secretos. Sin esa clave no puedo armar el SQL."
            )
        cuerpo = {
            "model": self.config.modelo,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": usuario},
            ],
            "response_format": {"type": "json_object"},
        }
        payload = self._post(
            URL_OPENROUTER,
            {
                "authorization": f"Bearer {self.config.openrouter_api_key}",
                "content-type": "application/json",
                "x-title": "Preguntas a la base de Ole",
            },
            cuerpo,
        )
        return _texto_openrouter(payload)

    def _post(self, url: str, headers: dict, cuerpo: dict) -> dict:
        # No mandamos temperature: Sonnet 5.5 y los modelos nuevos lo rechazan.
        if "temperature" in cuerpo or "top_p" in cuerpo or "top_k" in cuerpo:
            raise ErrorDeModelo("El pedido al modelo salió mal armado.")
        try:
            if self._cliente is not None:
                respuesta = self._cliente.post(url, headers=headers, json=cuerpo)
            else:
                respuesta = httpx.post(url, headers=headers, json=cuerpo, timeout=TIMEOUT)
        except httpx.HTTPError as error:
            raise ErrorDeModelo(
                "No pude hablar con el modelo. " + tapar_secretos(str(error), self.config.secretos())
            ) from error

        texto = respuesta.text
        if respuesta.status_code >= 400:
            detalle = tapar_secretos(texto[:500], self.config.secretos())
            raise ErrorDeModelo(
                f"El modelo contestó con un error {respuesta.status_code}. {detalle}"
            )
        try:
            return respuesta.json()
        except json.JSONDecodeError as error:
            raise ErrorDeModelo("El modelo no contestó JSON.") from error


def parsear_borrador(texto: str) -> BorradorSql:
    datos = _cargar_json(texto)
    grafico = str(datos.get("grafico") or "ninguno").strip().lower()
    if grafico not in {"barras", "lineas", "ninguno"}:
        grafico = "ninguno"
    return BorradorSql(
        sql=str(datos.get("sql") or "").strip(),
        aclaracion=str(datos.get("aclaracion") or "").strip(),
        grafico=grafico,
        eje_x=str(datos.get("eje_x") or "").strip(),
        eje_y=str(datos.get("eje_y") or "").strip(),
    )


def _cargar_json(texto: str) -> dict:
    limpio = (texto or "").strip()
    if limpio.startswith("```"):
        lineas = limpio.splitlines()
        if lineas and lineas[0].startswith("```"):
            lineas = lineas[1:]
        if lineas and lineas[-1].strip().startswith("```"):
            lineas = lineas[:-1]
        limpio = "\n".join(lineas).strip()
    inicio = limpio.find("{")
    fin = limpio.rfind("}")
    if inicio == -1 or fin == -1 or fin < inicio:
        raise ErrorDeModelo("El modelo no devolvió un JSON con la consulta.")
    try:
        datos = json.loads(limpio[inicio : fin + 1])
    except json.JSONDecodeError as error:
        raise ErrorDeModelo("El JSON del modelo no se pudo leer.") from error
    if not isinstance(datos, dict):
        raise ErrorDeModelo("El modelo no devolvió un objeto JSON.")
    return datos


def _texto_anthropic(payload: dict) -> str:
    partes = []
    for bloque in payload.get("content") or []:
        if isinstance(bloque, dict) and bloque.get("type") == "text":
            partes.append(bloque.get("text") or "")
    texto = "\n".join(parte for parte in partes if parte).strip()
    if not texto:
        raise ErrorDeModelo("El modelo no devolvió texto.")
    return texto


def _texto_openrouter(payload: dict) -> str:
    try:
        mensaje = payload["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as error:
        raise ErrorDeModelo("OpenRouter no devolvió una respuesta.") from error
    contenido = mensaje.get("content") if isinstance(mensaje, dict) else None
    if isinstance(contenido, str) and contenido.strip():
        return contenido
    if isinstance(contenido, list):
        partes = []
        for bloque in contenido:
            if isinstance(bloque, dict) and bloque.get("type") in {None, "text"}:
                partes.append(bloque.get("text") or "")
            elif isinstance(bloque, str):
                partes.append(bloque)
        texto = "\n".join(parte for parte in partes if parte).strip()
        if texto:
            return texto
    raise ErrorDeModelo("OpenRouter no devolvió texto.")
