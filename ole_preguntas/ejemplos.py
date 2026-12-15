"""Preguntas de ejemplo, armadas sobre tablas que existen en schema.json.

Sirven para probar el recorrido sin tener que inventar la primera consulta:
árbitros y Boca (det_rojas + lpf_2022_2026), rachas (v_partido_equipo),
goleadores (v_goles), ciclos de DT y sanciones del tribunal.
"""

EJEMPLOS: tuple[str, ...] = (
    "¿Qué árbitro expulsó más jugadores de Boca en la Liga Profesional 2022-2026?",
    "¿Cuál fue la racha más larga de River sin perder en lpf_2022_2026?",
    "¿Quiénes son los 10 máximos goleadores en det_goles?",
    "¿Qué director técnico tuvo el ciclo más corto en ciclos_dt?",
    "¿Qué clubes acumulan más partidos de sanción en el tribunal?",
)
