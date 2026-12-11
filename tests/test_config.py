"""Secretos, tope de filas y la contraseña de la pantalla."""

import pytest

from ole_preguntas.config import (
    MODELO_SONNET,
    ConfigInvalida,
    cargar_config,
    clave_coincide,
    con_ssl,
    mezclar_fuentes,
)


def test_sin_url_no_arranca():
    with pytest.raises(ConfigInvalida):
        cargar_config({})


def test_mock_no_exige_clave_de_modelo():
    config = cargar_config({"DATABASE_URL": "mock"})
    assert config.modo_mock
    assert config.tiene_modelo
    assert config.modelo == MODELO_SONNET
    assert config.limite_filas == 1000


def test_el_tope_no_se_va_de_rango():
    config = cargar_config({"DATABASE_URL": "mock", "LIMITE_FILAS": "999999"})
    assert config.limite_filas == 5000
    chico = cargar_config({"DATABASE_URL": "mock", "LIMITE_FILAS": "0"})
    assert chico.limite_filas == 1


def test_proveedor_desconocido():
    with pytest.raises(ConfigInvalida):
        cargar_config({"DATABASE_URL": "mock", "LLM_PROVIDER": "gemini"})


def test_los_secretos_pisan_al_entorno():
    datos = mezclar_fuentes(
        {"DATABASE_URL": "mock", "APP_PASSWORD": "del-entorno"},
        {"APP_PASSWORD": "de-los-secretos"},
    )
    assert datos["APP_PASSWORD"] == "de-los-secretos"
    assert datos["DATABASE_URL"] == "mock"


def test_clave_de_la_app():
    assert clave_coincide("secreta", "secreta")
    assert not clave_coincide("otra", "secreta")
    assert clave_coincide("lo que sea", "")


def test_sslmode_se_agrega_una_sola_vez():
    url = con_ssl("postgresql://ole_lectura.ref:clave@pooler:6543/postgres")
    assert "sslmode=require" in url
    de_nuevo = con_ssl(url)
    assert de_nuevo.count("sslmode") == 1
