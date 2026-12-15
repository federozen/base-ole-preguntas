"""Evaluación de las preguntas en castellano contra la base de Olé.

El archivo ``preguntas.yaml`` tiene la pregunta, el SQL de referencia y la
respuesta esperada. ``correr`` manda cada pregunta por el mismo recorrido
que la app (modelo, validador, Postgres en solo lectura) y compara la tabla.
"""
