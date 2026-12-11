"""El pedido al modelo no manda temperature y no deja pasar la clave en un error."""

import json

import httpx

from ole_preguntas.config import cargar_config
from ole_preguntas.llm import ClienteLLM, ErrorDeModelo


def _config(**extra):
    base = {
        "DATABASE_URL": "mock",
        "LLM_PROVIDER": "anthropic",
        "LLM_MODEL": "claude-sonnet-5-5",
        "ANTHROPIC_API_KEY": "clave-anthropic-secreta",
        "LLM_EFFORT": "medium",
    }
    base.update(extra)
    return cargar_config(base)


def test_anthropic_pide_json_sin_temperature_e_ignora_el_pensamiento():
    visto = {}

    def handler(request: httpx.Request) -> httpx.Response:
        visto["url"] = str(request.url)
        visto["clave"] = request.headers.get("x-api-key")
        visto["version"] = request.headers.get("anthropic-version")
        cuerpo = json.loads(request.content)
        visto["cuerpo"] = cuerpo
        return httpx.Response(
            200,
            json={
                "stop_reason": "end_turn",
                "content": [
                    {"type": "thinking", "thinking": "no tengo que salir"},
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "sql": "SELECT club FROM ole.titulos_por_club",
                                "aclaracion": "",
                                "grafico": "barras",
                                "eje_x": "club",
                                "eje_y": "",
                            }
                        ),
                    },
                ],
            },
        )

    cliente = ClienteLLM(_config(), httpx.Client(transport=httpx.MockTransport(handler)))
    borrador = cliente.pedir_sql("¿cuántos títulos hay?", "catalogo corto")
    assert borrador.sql.startswith("SELECT")
    assert "temperature" not in visto["cuerpo"]
    assert "top_p" not in visto["cuerpo"]
    assert visto["cuerpo"]["model"] == "claude-sonnet-5-5"
    assert visto["cuerpo"]["output_config"]["effort"] == "medium"
    assert visto["cuerpo"]["output_config"]["format"]["type"] == "json_schema"
    assert visto["clave"] == "clave-anthropic-secreta"
    assert visto["version"] == "2023-06-01"
    assert "messages" in visto["url"]


def test_un_error_no_repite_la_clave():
    def handler(request: httpx.Request) -> httpx.Response:
        clave = request.headers.get("x-api-key")
        return httpx.Response(401, text=f"invalid key {clave}")

    cliente = ClienteLLM(_config(), httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        cliente.pedir_sql("hola", "catalogo")
    except ErrorDeModelo as error:
        assert "clave-anthropic-secreta" not in error.mensaje
        assert "[secreto]" in error.mensaje
    else:
        raise AssertionError("tenía que fallar")


def test_openrouter_usa_su_endpoint():
    visto = {}

    def handler(request: httpx.Request) -> httpx.Response:
        visto["url"] = str(request.url)
        visto["auth"] = request.headers.get("authorization")
        cuerpo = json.loads(request.content)
        visto["cuerpo"] = cuerpo
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"respuesta": "Son 4 filas."}'}}]},
        )

    config = _config(
        LLM_PROVIDER="openrouter",
        LLM_MODEL="anthropic/claude-sonnet-5.5",
        OPENROUTER_API_KEY="clave-openrouter-secreta",
        ANTHROPIC_API_KEY="",
    )
    cliente = ClienteLLM(config, httpx.Client(transport=httpx.MockTransport(handler)))
    from ole_preguntas.consulta import ResultadoTabla

    texto = cliente.resumir(
        "¿cuántos?",
        "SELECT 1",
        ResultadoTabla(["n"], [[4]]),
    )
    assert texto == "Son 4 filas."
    assert "openrouter.ai" in visto["url"]
    assert visto["auth"] == "Bearer clave-openrouter-secreta"
    assert visto["cuerpo"]["model"] == "anthropic/claude-sonnet-5.5"
    assert "temperature" not in visto["cuerpo"]
