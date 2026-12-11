"""La app levanta contra la base simulada y recorre una pregunta de ejemplo."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parent.parent / "app.py"


def _app(**secretos) -> AppTest:
    aplicacion = AppTest.from_file(APP, default_timeout=40)
    datos = {"DATABASE_URL": "mock", "MODO_MOCK": True}
    datos.update(secretos)
    for clave, valor in datos.items():
        aplicacion.secrets[clave] = valor
    return aplicacion


def test_el_ejemplo_de_boca_muestra_tabla_y_sql():
    aplicacion = _app()
    aplicacion.run()
    assert not aplicacion.exception

    boton = next(boton for boton in aplicacion.sidebar.button if "Boca" in boton.label)
    aplicacion = boton.click().run()
    assert not aplicacion.exception

    textos = " ".join(getattr(elemento, "value", "") or "" for elemento in aplicacion.markdown)
    textos += " ".join(getattr(elemento, "value", "") or "" for elemento in aplicacion.caption)
    assert "simulad" in textos.lower()
    assert aplicacion.dataframe
    assert any("expulsiones" in str(df.value.columns) for df in aplicacion.dataframe)


def test_sin_la_contrasena_no_se_ven_los_ejemplos():
    aplicacion = _app(APP_PASSWORD="clave-de-la-app")
    aplicacion.run()
    assert not aplicacion.exception
    assert aplicacion.sidebar.button == []
    assert any("Contraseña" in (campo.label or "") for campo in aplicacion.text_input)

    aplicacion.text_input[0].set_value("mal")
    aplicacion = aplicacion.button[0].click().run()
    assert not aplicacion.exception
    errores = " ".join(getattr(elemento, "value", "") or "" for elemento in aplicacion.error)
    assert "no coincide" in errores
    assert aplicacion.sidebar.button == []
