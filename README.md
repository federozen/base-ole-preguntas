# Preguntas a la base de Olé

Federico escribe una pregunta en castellano sobre la base de fútbol argentino y la app le devuelve una respuesta corta, la tabla (con CSV), el SQL y un gráfico cuando la tabla lo banca.

La base es Postgres 17 en Supabase, proyecto `fpbrffpdtnojwunlifyp`, esquema `ole`. El rol `ole_lectura` ya existe: puede hacer `SELECT` en todo `ole`, tiene `default_transaction_read_only` y un `statement_timeout` de 15 segundos, y el `search_path` apunta a `ole`. La app no escribe. Si el modelo manda otra cosa que un `SELECT`, se rechaza antes de llegar a la base.

El catálogo que ve el modelo sale de `schema.json` y, en cada arranque, se cruza con `information_schema.columns`. Si más adelante aparece una tabla o una columna, entra sola.

## 1. Ponerle contraseña al rol `ole_lectura`

Entrá al proyecto en Supabase y abrí el **SQL Editor**. Pegá esto, con una contraseña larga que elijas vos. No uses la del rol `postgres`: esta es solo la de `ole_lectura`.

```sql
alter role ole_lectura password 'poné-una-contraseña-larga';
```

Si la contraseña lleva una comilla simple, duplicala (`O''Brien`). No dejes esta frase en un archivo del repo.

Esta contraseña no se muestra de nuevo. Si la perdés, volvé a correr el `ALTER ROLE`.

## 2. Copiar la cadena del pooler

1. En el proyecto, tocá **Connect** (arriba).
2. Elegí **Transaction pooler** (modo transacción, puerto `6543`).
3. Copiá la URI. El usuario tiene que quedar `ole_lectura.fpbrffpdtnojwunlifyp`, no `postgres` y no `ole_lectura` solo. El pooler compartido arma el usuario como `rol.project-ref`.
4. Reemplazá `[YOUR-PASSWORD]` por la contraseña del paso 1. Si tiene `&`, `#`, `?`, `@` o espacios, codificalos (un espacio pasa a ser `%20`, una `@` pasa a ser `%40`).
5. El host no se deduce de la región: hay más de un pooler por región. Dejalo tal cual lo copiaste.
6. Si la cadena no trae `sslmode`, agregale `?sslmode=require` al final.

Queda algo de esta forma, con el host que te dio Connect:

```text
postgresql://ole_lectura.fpbrffpdtnojwunlifyp:TU_CONTRASENA@aws-0-la-region-que-te-dio-connect.pooler.supabase.com:6543/postgres?sslmode=require
```

La app abre cada consulta en una transacción de solo lectura y desactiva los prepared statements (`prepare_threshold=None`), que el pooler en modo transacción no soporta. El puerto `5432` (modo sesión) también anda, pero el que hay que usar es el `6543`.

## 3. Publicarla en Streamlit Community Cloud

1. Este repo ya está en GitHub (`federozen/base-ole-preguntas`). Si estás en una rama, mergeala a `main` antes: Community Cloud despliega la rama que le indiques.
2. Entrá a [share.streamlit.io](https://share.streamlit.io) con la misma cuenta de GitHub.
3. **Create app**. Repositorio `federozen/base-ole-preguntas`, rama `main`, archivo principal `app.py`. La versión de Python está en `runtime.txt` (3.12).
4. En **Advanced settings → Secrets**, pegá el contenido de `.streamlit/secrets.toml.example` ya completado. Tiene que incluir `DATABASE_URL`, `LLM_PROVIDER`, `LLM_MODEL` y la clave del modelo.
5. Deploy.

El link queda público. Completá `APP_PASSWORD` en los secretos para que pida contraseña antes de mostrar la base. Si lo dejás vacío, entra cualquiera que tenga la URL.

Para el modelo, por defecto:

```toml
LLM_PROVIDER = "anthropic"
LLM_MODEL = "claude-sonnet-5-5"
ANTHROPIC_API_KEY = "sk-ant-..."
LLM_EFFORT = "medium"
```

`claude-sonnet-5-5` es el Sonnet vigente en la API de Anthropic. Si más adelante sale otro, cambiá `LLM_MODEL` sin tocar el código.

Si preferís OpenRouter (API compatible con OpenAI):

```toml
LLM_PROVIDER = "openrouter"
LLM_MODEL = "anthropic/claude-sonnet-5.5"
OPENROUTER_API_KEY = "sk-or-..."
```

El id de OpenRouter no es el mismo que el de Anthropic: usá el que figure en el catálogo de OpenRouter.

Cada pregunta gasta una llamada para el SQL y otra para el resumen. Si el SQL falla, hay un solo reintento.

## 4. Correrla en tu máquina

Necesitás Python 3.12.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Editá `.streamlit/secrets.toml` con la cadena del paso 2 y la clave del modelo. Después:

```bash
streamlit run app.py
```

Se abre en `http://localhost:8501`.

### Probar sin la base

Si todavía no tenés la contraseña del rol, o no querés gastar una llamada al modelo, dejá los secretos así:

```toml
DATABASE_URL = "mock"
MODO_MOCK = true
```

La pantalla funciona igual, con un cartel de que los números son simulados. No los publiques.

## Cómo se hace una pregunta

Abajo escribís, o tocás un ejemplo de la izquierda (árbitro que más expulsó jugadores de Boca, racha de River, goleadores, ciclo de DT más corto, sanciones del tribunal). La app muestra:

- una respuesta corta en castellano, solo con lo que devolvió la consulta;
- la tabla y un botón para bajar el CSV;
- el SQL, en un desplegable;
- un gráfico de barras o de líneas cuando hay una categoría, o una fecha, y una medida.

Si la base no alcanza, lo dice y no completa el hueco con memoria del modelo. Las preguntas de la sesión quedan a la izquierda hasta que las limpiás o cerrás la pestaña.

## Qué mira el modelo

`schema.json` describe las tablas que se cargaron (partidos, goles, tarjetas, árbitros, ciclos de DT, sanciones, Copa Argentina, Conmebol y el resto) y las vistas de lectura `v_partido_equipo`, `v_partido`, `v_goles` y `club_alias`. Para resultados, rachas, historial, local/visitante y «hace cuánto», el modelo usa `v_partido_equipo`. Para goleadores, `v_goles`. Para el nombre del club, `club_alias` con `ole.sin_tildes`, y avisa si aparece un homónimo de otro país (River Plate y River Plate de Montevideo no se mezclan). El resto sigue igual: en tribunal y sanciones se agrupa por `club_canonico`, los torneos y las fases son texto libre, `fecha` es `date` y `hora` es `text`, y la familia `det_*` se une con `lpf_2022_2026` por `event_id` cuando la pregunta es de tarjetas o de VAR.

Al arrancar, la app lee `information_schema.columns` del esquema `ole` y, para las vistas materializadas (que ese catálogo no lista), `pg_catalog`. Una columna nueva se marca como nueva. Una que ya no está, se saca. Si la base no responde, sigue con `schema.json` y lo avisa en la barra. La app no carga ni reemplaza tablas: eso vive fuera de este repo. Un `DROP TABLE` o un `to_sql(if_exists='replace')` sobre esas tablas ahora falla, porque las vistas dependen de ellas. La carga tiene que truncar e insertar (o dropear y recrear las vistas alrededor) y, si tocó equipos o equivalencias, correr `REFRESH MATERIALIZED VIEW ole.club_alias`.

## Seguridad de la consulta

Antes de ejecutar, el SQL se parsea (sqlglot, dialecto postgres). Tiene que ser una sola sentencia `SELECT` o `WITH ... SELECT` (vale `UNION`, `INTERSECT` y `EXCEPT`). Se rechaza cualquier escritura, `SELECT INTO`, `FOR UPDATE`, otro esquema que no sea `ole`, y funciones como `pg_sleep`, `set_config` o `pg_read_file`. Se corre el SQL que sale del validador, no el texto crudo del modelo.

Si no trae `LIMIT`, se le pone uno (1000, o el valor de `LIMITE_FILAS`, con un techo de 5000). Si pide más, se baja. Un `LIMIT` más chico se respeta. El tope es de la consulta de afuera: un `COUNT(*)` sigue contando todo, y a la pantalla no le llegan más filas que el tope.

La conexión es de solo lectura además del rol, que ya no puede escribir. El `statement_timeout` de 15 segundos es el del rol. Si Postgres devuelve un error, el modelo ve ese error y prueba una vez más. La segunda falla se muestra, con el SQL.

## Tests

No hace falta la base real. Las consultas se prueban con una conexión falsa y el modelo, con respuestas HTTP armadas.

```bash
pip install -r requirements.txt
pytest
```

## Evaluación

`eval/preguntas.yaml` tiene 80 preguntas en rioplatense, el SQL de referencia y la respuesta que dio ese SQL. El runner manda cada pregunta por el mismo camino que la pantalla (el modelo escribe el SELECT, el validador lo revisa, Postgres lo corre en solo lectura) y compara la tabla con la foto. No mira el texto del resumen. Cada ítem dice cómo comparar: un número exacto, un conjunto de valores, una fecha, un número con tolerancia, o las filas enteras. El orden de las filas y el nombre de las columnas no importan.

```bash
python -m eval.correr
python -m eval.correr --solo-referencia
python -m eval.correr --categoria rachas
```

`--solo-referencia` no llama al modelo: vuelve a correr el SQL de referencia y avisa si la base se movió. Sin `DATABASE_URL`, o con `mock`, no hace nada y lo dice. Lo mismo si falta la clave del modelo.

El scorecard imprime el total, el corte por categoría y, en cada fallo, la pregunta, la regla, lo esperado, lo que volvió y el SQL que armó el modelo.

Para que corra solo en GitHub: en el repo, Settings → Secrets and variables → Actions → New repository secret. Los nombres son los de la app.

| Secreto | Para qué |
| --- | --- |
| `DATABASE_URL` | La cadena del pooler, la misma de Streamlit. |
| `ANTHROPIC_API_KEY` | Si `LLM_PROVIDER` es anthropic o lo dejás vacío. |
| `OPENROUTER_API_KEY` | Si `LLM_PROVIDER` es openrouter. |
| `LLM_PROVIDER` | Opcional. Vacío usa anthropic. |
| `LLM_MODEL` | Opcional. Vacío usa el Sonnet de la app. |
| `LLM_EFFORT` | Opcional. |
| `LIMITE_FILAS` | Opcional. |

El workflow (`.github/workflows/evaluacion.yml`) corre los tests y la deriva de la base en cada pull request y en cada push a `main`. La batería contra el modelo queda para cuando lo disparás a mano, así un PR no gasta créditos. Si falta un secreto, ese paso se salta con un mensaje y no marca el check en rojo: no es un fallo del modelo. Cuando los secretos están y una pregunta no da la respuesta, el check queda rojo y el resumen del job muestra el scorecard.

## Secretos

| Clave | Para qué |
| --- | --- |
| `DATABASE_URL` | Cadena del pooler. `mock` para la prueba local. |
| `MODO_MOCK` | `true` fuerza la base simulada aunque haya una URL real. |
| `LLM_PROVIDER` | `anthropic` u `openrouter`. |
| `LLM_MODEL` | Id del modelo. Vacío usa `claude-sonnet-5-5` en Anthropic. |
| `LLM_EFFORT` | `low`, `medium`, `high`, `xhigh` o `max`. |
| `ANTHROPIC_API_KEY` | Clave de Anthropic. |
| `OPENROUTER_API_KEY` | Clave de OpenRouter. |
| `APP_PASSWORD` | Contraseña de la pantalla. Vacía la deja abierta. |
| `LIMITE_FILAS` | Tope de filas, entre 1 y 5000. |

Nada de esto va en el código ni en git. `.streamlit/secrets.toml` está ignorado.
