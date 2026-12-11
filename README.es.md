**🇬🇧 [English](README.md) · 🇪🇸 [Español](README.es.md) · 🇷🇺 [Русский](README.ru.md)**

# Relate Doctor

## Dos personas se registran como `alex`. Las dos entran.

Ningún error. Ningún aviso. Todas las consultas pasaron su comprobación.

Basta con **una línea del esquema que no sobrevive al paso de Neo4j a Relate**. La base de datos no puede crear la regla, el código que confiaba en ella sigue funcionando y nadie se entera. Encontramos justo una línea así en **un ejemplo oficial de Neo4j**.

**Relate Doctor la encuentra antes que tus usuarios, te enseña por qué como un camino en un grafo y escribe la solución.**

<a href="https://youtu.be/JuQEoV9zSPI"><img src="docs/img/video-button.jpg" width="640" alt="Mira el vídeo de demostración (1:48)"></a>

### 👉 [**Pruébalo ahora en tu navegador**](https://nurready-cmyk.github.io/relate-doctor/demo/live.html): Relate real, sin instalar. **Pega el enlace de cualquier repositorio público de GitHub** (o tu propio Cypher) y obtén sus riesgos en segundos, o [recorre la aplicación](https://nurready-cmyk.github.io/relate-doctor/demo/index.html) (ejecución grabada).

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/nurready-cmyk/relate-doctor): la aplicación completa en la nube, nada en tu equipo; sube tu proyecto como zip. La página en vivo abre en segundos; un Codespace tarda uno o dos minutos en arrancar.

🤖 **Funciona con tu agente de IA.** Claude, Cursor o cualquier cliente MCP puede llamar a Relate Doctor: la IA propone una reescritura, el planificador real de Relate decide, y se detecta la reescritura que en silencio protege otra propiedad. [Cómo](#mcp-ai-agents)

[![CI](https://github.com/nurready-cmyk/relate-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/nurready-cmyk/relate-doctor/actions/workflows/ci.yml)
![Relate](https://img.shields.io/badge/Relate-embedded%20%2B%20WebAssembly-e8432c)
![License](https://img.shields.io/badge/license-MIT-1c1a17)

| **4** | **cientos de 1000** | **7 → 0** |
|:---:|:---:|:---:|
| garantías perdidas en silencio en un ejemplo oficial de Neo4j | nombres duplicados en nuestra prueba de carrera sin restricción, con cero errores | sentencias rechazadas en ese ejemplo tras un solo parche generado |

![Toda la historia en una imagen: la regla rechazada, la propiedad que protegía y las consultas que aún la usan](docs/img/hook-graph.png)

### ▶ Compruébalo tú mismo en 60 segundos

```bash
git clone https://github.com/nurready-cmyk/relate-doctor.git
cd relate-doctor
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m relate_doctor ui
```

Luego pulsa **Try the demo shop**. Sin cuenta, sin clave de API, nada sale de tu equipo. ¿Sin terminal a mano? [Ábrelo en un GitHub Codespace](https://codespaces.new/nurready-cmyk/relate-doctor): instala todo y arranca la aplicación.

Creado por **Nurlan Dyussembayev** para el [Relate by Neo4j Hackathon 2026](https://relate.devpost.com/) (tema: «Context, Connected»).

> Verificado con Python 3.11+ y `relate-db` 1.4.0. Comprobado de nuevo con **Relate 1.6.0** (publicado el 8 de diciembre de 2026): la tienda de demostración, el ejemplo oficial, el parche (7 → 0, 4 → 0) y el consejo para `llm-graph-builder` dan los mismos resultados, consulta por consulta. También con 1.5.0.

---

## 🎬 Acto 1 — La línea que desaparece

[`neo4j-movies-template`](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/setup.cql#L11) declara «`User.username` es único» con la sintaxis antigua. Relate rechaza esa línea. El [registro](https://github.com/neo4j-examples/neo4j-movies-template/blob/a283f60d357c4bce5e6c5057f128fc43a023ad2c/api/models/users.js#L11) sigue pasando la planificación: comprueba que el nombre esté libre y luego crea el usuario. Tras la migración, nada impediría que dos registros simultáneos tomaran el mismo nombre.

El mismo análisis halla la unicidad perdida de `User.id` y `Genre.id`, y una propiedad obligatoria perdida, `RATED.rating`. Reproducir: `python scripts/real_world_scan.py --check --project neo4j-movies-template`. *Riesgos potenciales hallados por una comprobación acotada, no errores demostrados.*

![El mismo ejemplo oficial en la app local: 36 plan built, 7 rejected, 20 need review, cuatro garantías perdidas](docs/img/real-project.png)

---

## 💥 Acto 2 — Lo que cuesta

**Medimos lo que está en juego** en servidores locales Relate 1.5.0 y 1.6.0: 1000 nombres, 8 escrituras `MERGE` simultáneas para cada uno.

| | Sin restricción | Con la restricción |
|---|---|---|
| Nombres que acabaron duplicados (14 ejecuciones, nuestro portátil) | **de 390 a más de 600 de 1000** | **0** |
| Errores devueltos al escritor | ninguno: los duplicados son silenciosos | `write-write conflict`, se puede reintentar |
| Dos transacciones solapadas, un nombre | 2 nodos | 1 nodo |

Es el comportamiento esperado de una base de datos, no un defecto de Relate; por eso importa la declaración que falta. Las cifras varían con el tiempo de ejecución; una ejecución guardada está en `docs/race-proof.json`. Repítelo con el [servidor Relate](https://github.com/relatedb/relate/releases/tag/v1.5.0):

```bash
relate serve -d :memory: --http 17474 --auth none
python scripts/race_proof.py
```

---

## 🔧 Acto 3 — La solución, escrita por ti

**Y además los corrige.** `python -m relate_doctor fix <the example's folder>` escribe un parche con las reescrituras que el planificador acepta y lo vuelve a comprobar en una copia temporal: rechazos 7 → 0, garantías perdidas 4 → 0. Se aplica con `git apply`. Un plan construido sigue sin demostrar los mismos resultados que en Neo4j.

![Parche de migración del ejemplo oficial: rechazos de 7 a 0, garantías perdidas de 4 a 0](docs/img/migration-patch.png)

---

## 🧩 Giro final — ni siquiera hace falta migrar

`MERGE (d:Document {fileName: $f})` significa «hay un solo documento con este nombre». Si ninguna restricción lo dice, la base de datos no lo promete, y [la documentación de Relate](vendor/relate-docs/limitations.md) indica que los escritores concurrentes solo se distinguen al confirmar para valores *con restricción*.

Relate Doctor lista esas claves y una restricción comprobada por el planificador para cada una. Ejemplo: en `llm-graph-builder` de Neo4j Labs, [cuatro consultas obtienen o crean un `Document` por `fileName`](https://github.com/neo4j-labs/llm-graph-builder/blob/a728de68d8c75720081816d47b5900a84d93fdcf/backend/src/graphDB_dataAccess.py#L31), y el repositorio solo declara una restricción para `__Community__.id`. No hace falta migrar: vale para cualquier proyecto Cypher. *Es un consejo, no un error demostrado: la restricción puede crearse fuera del repositorio.* Nunca cambia los códigos de salida ni el filtro de CI.

---

## ⭐ Por qué Relate Doctor es diferente — y qué sale mal sin él

Todo equipo de Neo4j que mira Relate se hace una pregunta: **«¿Sobrevivirá mi código a la migración y seguirá protegiendo mis datos?»** Cada fila es un riesgo que ese equipo lleva a la migración, y cómo Relate Doctor lo cierra.

| Sin él… | Relate Doctor | Compruébalo |
|---|---|---|
| 🔬 Una consulta que parece correcta a una expresión regular o a una revisión de código es rechazada por Relate, y te enteras en producción | **El planificador real de Relate revisa cada consulta.** Las consultas solo se planifican (`EXPLAIN`), nunca se ejecutan | `python -m relate_doctor check examples/shop_app` |
| 🕳️ Cada consulta pasa su propia revisión, la regla del esquema que las sostenía desaparece y los duplicados llegan en silencio: cientos de 1000 en nuestra prueba de carrera, sin ningún error | **El riesgo oculto de migración como un camino en un grafo de Relate:** regla rechazada → la propiedad que protegía → cada consulta que aún depende de ella | Grafo de riesgos en la app, §8 |
| 🔧 Un informe solo significa días de reescritura a mano y nuevos errores en ella | **Un parche de migración, no solo un informe:** todas las reescrituras aceptadas por el planificador en un parche `git apply`, comprobado de nuevo en una copia temporal (ejemplo oficial de Neo4j: rechazadas 7 → 0, garantías perdidas 4 → 0); tus archivos nunca se modifican | `python -m relate_doctor fix <rutas>` |
| 🤖 Un agente de IA «arregla» una consulta de modo que protege otra propiedad, o cambia su lógica en silencio, y nadie se da cuenta | **La IA propone, Relate verifica:** un servidor MCP donde decide el planificador de Relate; una reescritura que cambia la garantía o la lógica no se aprueba | [MCP para agentes de IA](#mcp-ai-agents) |
| 🧩 Una clave que el código obtiene o crea con `MERGE` no tiene ninguna regla de unicidad, así que escrituras paralelas pueden duplicarla, con migración o sin ella | **Reglas que nadie declaró:** cada clave así, con una restricción comprobada por el planificador | `[ADVICE]` en la CLI, pantalla de resultados |
| 🌐 Una herramienta que exige instalación, cuenta o clave nunca se prueba | **Pega un enlace a cualquier repositorio público de GitHub** y Relate real (WebAssembly) lo revisa en tu pestaña en segundos | [página en vivo](https://nurready-cmyk.github.io/relate-doctor/demo/live.html) |
| 🚦 Una revisión única antes de migrar deja pasar el siguiente commit arriesgado al día siguiente | **Una barrera en los pull requests:** una GitHub Action se pone en rojo ante una consulta rechazada o un riesgo oculto, con notas en las líneas exactas, y también cuando no se pudo revisar nada | [GitHub Actions](#-úsalo-como-barrera-en-los-pull-requests-github-actions) |
| 🛡️ Una herramienta que ejecuta el código del proyecto es un riesgo con código en el que no confías, y un análisis vacío presentado como «limpio» da falsa seguridad | **Segura por diseño:** el código del proyecto nunca se importa ni se ejecuta; un archivo no leído o un análisis vacío nunca se presenta como limpio | §10 |
| ⚖️ Nadie confía en cifras que no puede volver a comprobar | **Reproducible y honesta:** SHA exactos de commits, JSON guardados, un comando por afirmación y límites claros (ningún método prueba los mismos resultados que en Neo4j) | `docs/real-world.json`, `docs/evaluation.md` |

**Una sola herramienta cierra todos estos riesgos, desde el primer análisis hasta el último pull request.**

---

## ⚡ En un vistazo

| Qué puntúa el hackathon | Qué hace este proyecto | Compruébalo |
|---|---|---|
| **Relate y contexto conectado** | Las respuestas son caminos en un grafo Relate: *regla rechazada → propiedad → consultas que aún pasan*. Una comprobación consulta a consulta no lo ve | Cypher del §8, grafo de riesgo en la app |
| **Funcionalidad** | CLI, app web local, parche de migración, GitHub Action, servidor MCP, página WebAssembly en vivo; 290 pruebas, CI en Linux, macOS y Windows | `.github/workflows/ci.yml` |
| **Utilidad** | Un equipo que sale de Neo4j sabe qué se rompe, qué *deja de estar protegido sin avisar*, y recibe un parche | el ejemplo oficial de Neo4j, abajo |
| **Documentación y reproducibilidad** | Tres idiomas, capturas reales, cada número se reproduce con un comando | §6, `docs/real-world.json` |
| **Creatividad** | Comprueba no solo lo que el código dice, sino **lo que el código da por supuesto** | «Giro final» y «Por qué Relate Doctor es diferente», arriba |

**Capacidades de Relate usadas:** Python embebido (filtro del planificador con `EXPLAIN`, base en memoria y de un solo archivo, Cypher sobre el grafo del proyecto) y WebAssembly en el navegador. **Terceros:** `tree-sitter`. **Herramientas de IA:** Claude Code, Kiro, ChatGPT (§11). El producto no usa ningún LLM ni claves de API.

---

## Para el jurado — 60 segundos

1. **Ejecútalo:** sin instalar nada: la [página en vivo](https://nurready-cmyk.github.io/relate-doctor/demo/live.html) muestra el hallazgo y comprueba cualquier repositorio público de GitHub (un clic para el ejemplo oficial de Neo4j); el [Codespace](https://codespaces.new/nurready-cmyk/relate-doctor) ejecuta la aplicación completa. En local: `pip install -r requirements.txt`, luego `python -m relate_doctor ui` y pulsa **Try the demo shop**. O `python3 -m http.server -d docs/demo` y abre `http://localhost:8000/live.html`: Relate funciona en tu pestaña.
2. **Lea el resultado:** 46 planes construidos / 10 rechazadas / 3 requieren revisión — y la tarjeta roja: la unicidad de `Order.id` no está establecida, mientras 4 consultas que usan esa clave pasan la planificación.
3. **Vea la prueba:** grafo de riesgo → *Before / after* → **Prove it** (motor en vivo) → **Re-check with fix** (copia temporal; riesgos ocultos 1 → 0, rechazos 10 → 9).
4. **Llévese la corrección:** en la pantalla de resultado, **Build the migration patch** (tienda de demo: rechazos 10 → 7, garantías perdidas 1 → 0; lo que no tiene reescritura automática queda listado).

Luego, si quiere profundidad: el Cypher ejecutable está en §8, el informe completo es `docs/demo-report.html` y la tabla de afirmaciones sigue a §5.

---

## 🤝 Por qué importa para Relate, y qué viene después

Lo primero que hace un equipo de Neo4j con Relate es traer su código. Si en ese paso se pierde una regla en silencio, la culpa recae en la base nueva por algo que nunca hizo. Relate Doctor convierte ese momento en una lista, un dibujo y un parche: reduce el riesgo de decir sí a Relate.

Lo que construiría después, idealmente junto al equipo de Relate:

1. **Un paso de migración propio**: la misma comprobación como subcomando de `relate`, para que nadie tenga que buscar otra herramienta.
2. **Más lenguajes**: aplicaciones en Java, Go y C#, donde vive buena parte del código de Neo4j.
3. **Comparación con la base en marcha**: leer las restricciones que de verdad existen en Neo4j, no solo las escritas en el repositorio.

Si os resulta útil, me encantaría trabajarlo con vosotros.

---

![Cómo funciona Relate Doctor](docs/infographic.es.svg)

---

## Quién lo necesita — y quién no

- **Lo necesita:** un equipo que migra una aplicación Neo4j a Relate y aún conserva scripts de esquema de la época de Neo4j 4, construcciones eliminadas o llamadas `apoc.*`/`gds.*`; un agente de IA que escribe Cypher para Relate.
- **Lo necesita menos:** el código que ya usa la sintaxis actual. La comprobación con el planificador y la puerta de pull request siguen sirviendo, pero no espere garantías perdidas: Relate aceptó todas las formas actuales de restricción que probamos.
- **Todavía no:** Java, Go, C#, Kotlin, Ruby, PHP y los notebooks no se analizan. Los archivos que hablan con Neo4j aparecen como **no comprobados** (cobertura `PARTIAL`), nunca se omiten en silencio.
- **Con franqueza:** es una revisión de preparación para una migración y una puerta mientras dura, no un servicio de monitorización.

---

## 🚦 Úsalo como barrera en los pull requests (GitHub Actions)

Añádelo a un workflow; el job se pone rojo ante una consulta rechazada o un riesgo oculto, con anotaciones en las líneas exactas. También se pone rojo si no se pudo comprobar nada. `fail-on: review` hace fallar además las consultas que requieren revisión.

```yaml
- uses: actions/checkout@v4
- uses: nurready-cmyk/relate-doctor@main
  with:
    path: .
```

---

## Cómo se ve

Capturas reales de la app local (`python -m relate_doctor ui`), tienda de demostración.

![Pantalla de inicio: dos recibos con el mismo número de pedido](docs/img/start.png)

![Grafo de riesgo: declaración de unicidad rechazada, Order.id, cuatro consultas aprobadas](docs/img/risk-graph.png)

![Antes / después: sintaxis 4.x rechazada, sintaxis moderna aceptada, prueba del motor y nueva comprobación](docs/img/before-after.png)

*Los dos recibos de la pantalla de inicio son una ilustración de lo que puede pasar sin la restricción, no datos reales.*

---

## 1. El problema

Tienes una aplicación escrita para Neo4j: decenas de consultas Cypher repartidas entre código Python y JavaScript/TypeScript, archivos JSON y scripts `.cypher`. Quieres migrarla a Relate, la base de datos de grafos embebida. ¿Qué consultas funcionarán, cuáles no, y por qué?

Relate habla Cypher 25 pero no replica Neo4j al completo: no hay biblioteca Graph Data Science, una sola base de datos, constructos eliminados como `exists(n.p)` y `size(pattern)`, y una sintaxis de restricciones distinta. El error del motor dice *qué* falló, pero no *qué decisión oficial* define ese comportamiento ni qué hacer después.

## 2. Las consecuencias

- Las consultas se revisan una a una, a mano, o los problemas se descubren en tiempo de ejecución tras la migración.
- El caso peligroso no es la consulta que falla con ruido. Es la que **pasa** mientras la garantía de esquema en la que confía desapareció en silencio. En nuestro proyecto de demostración, la declaración de unicidad de `Order.id` está escrita con la sintaxis antigua de Neo4j 4.x (Neo4j 5 también la eliminó) y Relate la rechaza, mientras cuatro consultas que usan `Order.id` como clave pasan la planificación. Migrado tal cual, nada impone la unicidad esperada y los valores duplicados se vuelven posibles.
- Sin enlaces a la documentación oficial y a las decisiones de arquitectura (ADR), cada rechazo se convierte en una investigación.

## 3. Cómo la solución responde al problema

Relate Doctor comprueba las fuentes estáticas de Cypher compatibles de un proyecto (Python, JavaScript, TypeScript, JSON, `.cypher`/`.cql`) con el **planificador real de Relate** (tus consultas solo se planifican con `EXPLAIN`, nunca se ejecutan), clasifica cada consulta, vincula cada rechazo con las fuentes oficiales que puede demostrar y va un paso más allá: coloca el proyecto en un grafo Relate y formula preguntas que la comprobación por consulta no puede responder, incluida la pregunta del riesgo oculto.

Lo que el grafo hace posible (cada respuesta es una consulta Cypher que el juez puede repetir):

- qué causa raíz bloquea más consultas y cuántos archivos afecta;
- qué archivos quedan completamente listos una vez resuelta esa causa;
- qué decisiones (ADR) están corroboradas por **dos** caminos independientes (la sección de documentación cita el ADR **y** el ADR nombra el mismo error);
- **riesgo oculto de migración:** consultas con `PLAN_BUILT` que usan una clave cuya declaración de unicidad fue `REJECTED` y no tiene un equivalente aceptado.

Lo que deliberadamente **no** afirmamos: `PLAN_BUILT` significa que el planificador aceptó la sentencia, no que los resultados coincidan con Neo4j. Los enlaces a documentación nombran el error o documentan el constructo; nunca afirmamos que expliquen la causa (`explains_cause: NOT_ESTABLISHED`). Donde no existe una sección oficial, el informe lo dice (es el caso de `apoc.*`/`gds.*`).

## 4. Qué hemos construido

- `python -m relate_doctor check <rutas>` — extracción (`.cypher`, `.json`, `.py` vía `ast`, JavaScript/TypeScript vía `tree-sitter`), deduplicación, EXPLAIN en un subproceso con tiempos límite, estados `PLAN_BUILT` / `REJECTED` / `REVIEW_REQUIRED`, advertencias separadas del estado, correcciones verificadas por el planificador, códigos de salida 0/10/11 para CI.
- `python -m relate_doctor fix <ruta>` — un parche de migración con las reescrituras aceptadas por el planificador, comprobado de nuevo en una copia temporal; donde la consulta se arma por partes se lista para trabajo manual, nunca se adivina.
- **Riesgo oculto de migración** — la función descrita arriba, con una corrección de restricción verificada por el planificador y una prueba a nivel de motor (en una base vacía en memoria: dos `CREATE` con el mismo valor tienen éxito sin la restricción; el segundo es rechazado con ella).
- **Reglas no declaradas**: claves de `MERGE` de un solo nodo que ninguna restricción protege, respondidas con Cypher sobre el grafo (`(:Query)-[:GETS_OR_CREATES]->(:MergeKey)` sin `DECLARES_KEY`), con un `CREATE CONSTRAINT` comprobado por el planificador para valorar.
- **Un grafo de conocimiento persistente en Relate** (`store/relate_doctor.rl`, un solo archivo): 674 nodos ADR, 172 secciones de documentación, 44 tipos de error, más el propio proyecto analizado (archivos, consultas, bloqueadores, restricciones, usos de claves).
- **Un informe HTML autocontenido** (`docs/demo-report.html`, sin red ni bibliotecas): titular, la ruta del riesgo oculto (clicable), las 3 acciones prioritarias, el mapa de migración y todas las consultas.
- **Un servidor MCP para agentes de IA** (`python -m relate_doctor serve-mcp`): cuatro herramientas por stdio: `check_cypher`, `check_project_risks`, `verify_rewrite` (la IA propone una reescritura, el planificador de Relate decide, y una declaración debe mantener la misma garantía) y `migration_patch` (parche verificado por el planificador, comprobado de nuevo en una copia, sin tocar el proyecto). JSON-RPC 2.0 hecho a mano, sin dependencias — la misma decisión de ingeniería que tomó Relate para su propia superficie MCP («the tool surface is small enough that an external MCP SDK would only add dependency weight», `docs/api/mcp/description.md`, ADR-0232 §4). A diferencia del `relate serve --mcp` oficial (que **ejecuta** Cypher contra un almacén mediante `get_schema` / `read_cypher` / `write_cypher`), nuestro servidor nunca ejecuta consultas: las planifica e informa de riesgos. Son complementarios.
- **Una aplicación web local** (`python -m relate_doctor ui`, solo biblioteca estándar, solo 127.0.0.1): demo en un clic, progreso por etapas reales, el resultado principal, un grafo de riesgo interactivo dibujado solo desde el almacén, antes/después con prueba en el motor en vivo y una nueva comprobación sobre una copia temporal, todas las consultas con filtros y descarga de informes.
- **Una demo estática sin instalación** (`docs/demo/index.html`): las mismas pantallas reproduciendo datos grabados de una ejecución real, marcados claramente como grabación. `tests/test_static_demo.py` vuelve a verificar la grabación contra el motor en vivo.
- **Página en vivo** (`docs/demo/live.html`, requiere http, p. ej. `python3 -m http.server -d docs/demo`): Relate (WebAssembly) en tu pestaña construye el grafo de claves de la demo y responde el Cypher del riesgo oculto; puedes editar la declaración de unicidad y ver cambiar la respuesta, o pegar tu consulta. Tu texto solo se planifica con EXPLAIN; nada sale de la pestaña. Qué consulta usa qué clave viene de la ejecución grabada de la herramienta en Python.

## 5. ¿Cumplimos los requisitos de los organizadores?

| Requisito | Estado | Dónde verificar |
|---|---|---|
| Uso significativo de Relate | ✅ hecho | EXPLAIN, almacén de grafo persistente, Cypher sobre el grafo — §6–§8 |
| Repositorio público con el tema `relate` | ✅ hecho | público, temas `relate` y `relate-neo4j-hackathon` |
| Almacén persistente que el juez pueda abrir | ✅ hecho | `store/relate_doctor.rl` — abrir con `relate.Database("store/relate_doctor.rl", read_only=True)` |
| Código funcional con Relate ejecutándose de verdad | ✅ hecho | `pip install -r requirements.txt`, luego §6; 290 pruebas pasan |
| README con instalación | ✅ hecho | este archivo, §6 |
| Enlace a una demo que funciona | ✅ hecho | [página en vivo](https://nurready-cmyk.github.io/relate-doctor/demo/live.html), Relate ejecutándose en tu navegador |
| Vídeo de demostración de 1–2 minutos | ✅ [https://youtu.be/JuQEoV9zSPI](https://youtu.be/JuQEoV9zSPI) | guion: `docs/video-script.md` |
| Declaración de uso de IA | ✅ hecho | §11 |

El encaje con los criterios está resumido en **En un vistazo**, al principio (autoevaluación, sin puntuaciones).

## Afirmaciones que el juez puede verificar

| Afirmación | Verificar con |
|---|---|
| Tus consultas las planifica el motor real de Relate; nunca se ejecutan (solo la prueba separada en memoria ejecuta sus propios `CREATE` generados) | `python -m relate_doctor check examples/shop_app --json --out report.json`; los hechos del motor están fijados en `tests/test_hidden_risk.py` |
| Riesgo oculto: declaración de `Order.id` rechazada + 4 consultas dependientes | el Cypher de §8 contra `store/relate_doctor.rl` (devuelve 4 filas) |
| La corrección está verificada por el planificador y probada en el motor | botón **Prove it** en la UI, o `pytest tests/test_hidden_risk.py` |
| La nueva comprobación sobre una copia elimina el riesgo (1 → 0, rechazos 10 → 9) | botón **Re-check with fix** en la UI, o `pytest tests/test_web_server.py` |
| La demo grabada no está manipulada | `pytest tests/test_static_demo.py` — la compara con una ejecución nueva |
| 290 pruebas pasan | `pip install -r requirements-dev.txt && pytest` |

## Preguntas que el juez podría hacer

- **¿Por qué un grafo y no una tabla?** Sinceramente: algunas respuestas (recuentos por bloqueador) se pueden calcular sin grafo. El grafo se justifica donde importan los caminos: la consulta de riesgo oculto une una declaración rechazada a través de una propiedad con consultas aceptadas, con un `NOT EXISTS` que comprueba que no hay un equivalente aceptado, y la consulta de decisiones corroboradas cierra un bucle de dos caminos entre secciones de documentación y ADR. Ambas están en §8, listas para ejecutar.
- **¿Qué NO comprueba la herramienta?** La equivalencia de resultados con Neo4j (EXPLAIN planifica, nunca ejecuta), el contenido de las consultas dinámicas, las consultas ocultas tras constructores u OGM y las garantías de las que ninguna consulta visible depende. El riesgo oculto cubre unicidad (simple y compuesta), node keys y propiedades obligatorias.
- **¿En qué se diferencia de ejecutar EXPLAIN uno mismo?** Por consulta, en nada: el motor juzga. El valor está en el análisis entre artefactos (declaraciones de esquema frente a consultas), los enlaces a la documentación oficial, las correcciones verificadas por el planificador y el empaquetado (informe HTML, servidor MCP, aplicación web).
- **¿Necesita un LLM o claves de API?** No. El producto no usa modelos de lenguaje.
- **¿Hace falta iniciar sesión?** No. Se ejecuta en tu equipo; la aplicación web solo escucha en `127.0.0.1` y protege sus acciones con un token por sesión. La página del navegador no envía nada a ningún sitio.
- **En Relate 1.6, `relate pull` copia las restricciones de unicidad desde un Neo4j 5.x en vivo. ¿Sigue haciendo falta?** Sí, para el esquema que vive en el código: scripts de configuración que la aplicación ejecuta sobre un almacén nuevo, fixtures de prueba, entornos nuevos y proyectos que aún usan la sintaxis 4.x. `pull` copia lo que la base en vivo ya impone; Relate Doctor comprueba lo que declara tu repositorio y de lo que dependen tus consultas.

## 6. Instalación y ejecución

Requiere Python 3.11+ (verificado en 3.13.11). Sin claves de API: la herramienta no usa LLM.

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt     # relate-db==1.4.0
```

O instálelo como comando (desde un clon: `pip install .`):

```bash
pip install git+https://github.com/nurready-cmyk/relate-doctor.git
```

y después `relate-doctor ui` o `relate-doctor check <paths>`.

Comprobar el proyecto de demostración (una aplicación de tienda online escrita por nosotros para la demo — no es un proyecto real):

```bash
python -m relate_doctor check examples/shop_app
```

Salida real con Relate 1.4.0 (fijada por pruebas): 7 archivos, 58 consultas estáticas (56 únicas), 3 dinámicas sin resolver, 1 no-Cypher omitida → **PLAN_BUILT 46 | REJECTED 10 | REVIEW_REQUIRED 3**, 3 correcciones propuestas y aceptadas por el planificador, y:

```
[AT_RISK] hidden migration risk: uniqueness of Order.id is not established
   rejected declaration: examples/shop_app/cypher/schema.cypher:4
   depends on it (CREATE): examples/shop_app/app/orders.py:6
   depends on it (MATCH): examples/shop_app/app/orders.py:17
   depends on it (MATCH): examples/shop_app/app/orders.py:30
   depends on it (MERGE): examples/shop_app/app/orders.py:51
   fix [PLAN_BUILT]: CREATE CONSTRAINT order_id IF NOT EXISTS FOR (n:Order) REQUIRE n.id IS UNIQUE
   engine proof: without constraint 2 nodes with the same Order.id value after two CREATE statements; with constraint second CREATE rejected: ConstraintVerificationFailed
```

Informe HTML y JSON:

```bash
python -m relate_doctor check examples/shop_app --html report.html --json --out report.json
```

La aplicación web local (demo en un clic, sin cuentas, sin CDN, solo 127.0.0.1):

```bash
python -m relate_doctor ui
```

Códigos de salida: `0` todos los planes construidos · `10` hay rechazadas · `11` hay revisiones pendientes (sin rechazadas) · `1` error de la herramienta.

Servidor MCP (bloque de configuración para un cliente MCP):

```json
{
  "mcpServers": {
    "relate-doctor": {
      "command": "/path/to/.venv/bin/python",
      "args": ["-m", "relate_doctor", "serve-mcp"],
      "cwd": "/path/to/relate-doctor"
    }
  }
}
```

<a id="mcp-ai-agents"></a>**La IA propone, Relate verifica.** El servidor pide al agente llamar a `verify_rewrite` antes de sugerir cualquier reescritura. En el ejemplo oficial de Neo4j (salida real):

```text
verify_rewrite  original:  CREATE CONSTRAINT ON (n:User) ASSERT n.username IS UNIQUE
                rewritten: CREATE CONSTRAINT FOR (u:User) REQUIRE u.name IS UNIQUE
  -> GUARANTEE_CHANGED   (User.username -> User.name)
verify_rewrite  rewritten: CREATE CONSTRAINT user_username IF NOT EXISTS FOR (n:User) REQUIRE n.username IS UNIQUE
  -> REWRITE_ACCEPTED    (same guarantee, plan built)
```

La primera reescritura parece correcta y construye un plan, pero protegería `name` en lugar de `username`; solo la segunda mantiene la garantía. `migration_patch` en el mismo proyecto devuelve las 7 reescrituras de `setup.cql`, comprobadas en una copia: rechazadas 7 → 0, garantías perdidas 4 → 0, archivos sin tocar.

Reconstruir el almacén del grafo (también actualiza el mapa de migración de la demo dentro de él):

```bash
python -m relate_doctor build-store
```

Pruebas (290 pasan con Node.js y `jsdom`, que las pruebas de navegador necesitan; sin ellos aparecen como omitidas):

```bash
pip install -r requirements-dev.txt
pytest
```

La prueba sin conexión de las evidencias guardadas siempre se ejecuta. Una prueba opcional que vuelve a analizar los repositorios públicos se omite salvo que `RELATE_DOCTOR_REAL_WORLD_CHECKOUTS` apunte a los checkouts locales fijados.

### Integración continua

`.github/workflows/ci.yml` instala las dependencias fijadas, ejecuta las pruebas y comprueba el proyecto de demostración. El flujo falla explícitamente si esa comprobación no devuelve el código documentado `10` (hay rechazos). La insignia de CI al principio muestra la última ejecución. Un segundo trabajo ejecuta las mismas pruebas cada día con el `relate-db` más reciente de PyPI, para detectar una versión de Relate que cambie un veredicto antes de que la encuentre un usuario.

## 7. Cómo usa Relate

- **Modo:** `in memory` para las comprobaciones (`relate.Database(":memory:")` — una comprobación no debe cambiar nada persistente) y **single file** para el grafo de conocimiento (`store/relate_doctor.rl`; las comprobaciones construyen una copia temporal en `.cache/`, ignorada por git, por lo que `check` nunca modifica archivos rastreados).
- **Por qué este modo:** el modelo embebido significa cero infraestructura para el juez: el almacén es un solo archivo en el repositorio, abierto directamente con `relate.Database`.
- **Qué modela el grafo:** el proyecto del usuario — `(:File)-[:CONTAINS]->(:Query)-[:BLOCKED_BY]->(:Blocker)-[:RAISES]->(:ErrorKind)`, `(:Query)-[:DECLARES]->(:Constraint)-[:ON]->(:Property)`, `(:Query)-[:USES_KEY {how, line}]->(:Property)`, `(:Query)-[:DECLARES]->(:Guarantee)<-[:RELIES_ON]-(:Query)`, `(:Query)-[:GETS_OR_CREATES]->(:MergeKey)<-[:DECLARES_KEY]-(:Query)`; el conocimiento oficial — `(:Blocker)-[:DOCUMENTED_IN]->(:DocSection)-[:CITES]->(:Adr)`, `(:Adr)-[:SUPERSEDES|REFERENCES]->(:Adr)`, `(:DocSection)-[:NAMES|NAMES_CONSTRUCT]->(:ErrorKind)`.
- **Qué se usa de Relate:** `EXPLAIN` con planes estructurados y notificaciones vía la API de Python, campos de error del motor (`gql_status`, `kind`, `stage`), restricciones de unicidad (`FOR … REQUIRE … IS UNIQUE`, verificadas con el motor), un almacén persistente de un solo archivo y Cypher parametrizado con recorridos de longitud variable (`SUPERSEDES*0..`).

## 8. Cypher que el juez puede ejecutar

Abra el almacén: `relate.Database("store/relate_doctor.rl", read_only=True)` (o el CLI).

La consulta de riesgo oculto — el corazón del proyecto:

```cypher
MATCH (f:File)-[:CONTAINS]->(s:Query {status:'REJECTED'})-[:DECLARES]->(:Constraint)-[:ON]->(p:Property)
MATCH (q:Query {status:'PLAN_BUILT'})-[u:USES_KEY]->(p)
WHERE NOT EXISTS { (p)<-[:ON]-(:Constraint)<-[:DECLARES]-(:Query {status:'PLAN_BUILT'}) }
RETURN f.path, s.text, p.label, p.name, q.text, u.how
```

Qué causa raíz bloquea más consultas:

```cypher
MATCH (b:Blocker)<-[:BLOCKED_BY]-(q:Query)<-[:CONTAINS]-(f:File)
RETURN b.name AS blocker, count(DISTINCT q) AS queries, count(DISTINCT f) AS files
ORDER BY queries DESC, blocker
```

Decisiones corroboradas por dos caminos independientes:

```cypher
MATCH (a:Adr)<-[:CITES]-(:DocSection)<-[:DOCUMENTED_IN]-(b:Blocker)-[:RAISES]->(e:ErrorKind)<-[:MENTIONS]-(a)
WITH a, b ORDER BY b.name
RETURN a.name AS adr, collect(DISTINCT b.name) AS blockers
```

Qué secciones de documentación nombran un error y qué ADR citan:

```cypher
MATCH (e:ErrorKind {name: 'TraversalDepthExceeded'})<-[:NAMES]-(d:DocSection)-[:CITES]->(a:Adr)
RETURN d.file, d.heading, a.name
```

## 9. Dónde viven los datos

| Ruta | Qué es |
|---|---|
| `store/relate_doctor.rl` | grafo Relate persistente (un archivo): grafo de conocimiento + mapa de migración de la demo; reconstruir con `python -m relate_doctor build-store` |
| `vendor/relate-docs/` | copias sin modificar de la documentación pública de Relate (Apache-2.0); fuente y commit en `vendor/relate-docs/SOURCE.txt` |
| `examples/shop_app/` | proyecto de demostración (7 archivos: Python, `.cypher`, JSON) |
| `examples/neo4j_app/` | segunda entrada de ejemplo (3 archivos, 13 consultas estáticas → PLAN_BUILT 7 / REJECTED 6 / REVIEW_REQUIRED 1) |
| `docs/demo-report.html` | informe HTML de la demo — se abre sin instalación |
| `docs/demo/` | demo web sin instalación (abra `index.html`) |
| `relate_doctor/` | código fuente |
| `tests/` | 290 pruebas |

Los análisis reproducibles, solo con el planificador, de cuatro repositorios públicos fijados están registrados en [el manifiesto de proyectos reales](docs/real-world.json), con sus URL, SHA exactos, comandos, versión de Relate y JSON compacto guardado. El script clona fuera de este proyecto, nunca importa ni ejecuta el código objetivo y solo envía las consultas extraídas mediante `EXPLAIN`. Los resultados se registran tal cual y no demuestran incompatibilidad de la aplicación.

## 10. Limitaciones conocidas

- Solo se analizan las fuentes compatibles: Python, JavaScript, TypeScript, JSON y `.cypher`/`.cql`. Java, Go, C#, otros lenguajes y los notebooks aún no se leen: un archivo que habla con Neo4j se informa como no comprobado y la cobertura pasa a `PARTIAL`, igual que con archivos ilegibles y enlaces que salen del proyecto. La aplicación web solo descomprime archivos de código (hasta 50 MB de zip y 2000 archivos de código). En JavaScript/TypeScript solo se planifican las cadenas pasadas directamente a `.run`, `.query`, `.execute` o `.executeQuery` (se siguen constantes, `+` y `[…].join()` de constantes); lo demás se informa para revisión, un archivo que el analizador no puede leer entero se informa completo, y se omiten `node_modules`, `dist`, `build` y archivos minificados. Un análisis vacío nunca se informa como limpio: una ruta inexistente es un error y un proyecto sin archivos compatibles o sin consultas reconocidas se informa como cobertura incompleta (código 11).
- El hallazgo de riesgo oculto significa: existe una declaración de unicidad rechazada para una etiqueta y propiedad, y una consulta aceptada usa esa misma clave. No demuestra que la lógica de negocio dependa de la unicidad; marca un riesgo potencial que hay que revisar. Los usos de clave que el análisis no puede resolver se listan para revisión, no se descartan.
- La declaración rechazada de la demo es una forma de Neo4j 4.x que Neo4j 5 también eliminó, así que el riesgo afecta a proyectos que aún conservan esos scripts de esquema. En `relate-db` 1.4.0 probamos además nueve formas de restricción con sintaxis actual (unicidad simple y compuesta, node key, key, not-null, tipo de propiedad, unicidad en relaciones); todas fueron aceptadas. Una excepción: `OPTIONS {indexProvider: …}` se rechaza.
- `EXPLAIN` no ve errores que solo aparecen en ejecución; `PLAN_BUILT` nunca afirma equivalencia de resultados con Neo4j.
- La extracción del riesgo oculto es deliberadamente estrecha. Unicidad: declaraciones de una propiedad, con usos `(v:Label {prop: …})` en MATCH/MERGE/CREATE y `v.prop` en WHERE/SET. Node keys, unicidad compuesta y propiedades obligatorias: una consulta cuenta solo si usa visiblemente todas las propiedades declaradas; las propiedades de relación se siguen a través de un tipo inequívoco. Consultas dinámicas → `REVIEW_REQUIRED`. Una etiqueta sola nunca es un riesgo.
- Solo se analizan cadenas de consulta estáticas; las dinámicas se reportan, nunca se adivinan.
- Las correcciones están verificadas solo por el planificador; la preservación del comportamiento no se comprueba.
- En una base vacía, las advertencias dependientes del esquema (etiquetas desconocidas, índices ausentes) son ruidosas por naturaleza.
- Los resultados sobre conjuntos pequeños de consultas (decenas) no son estadísticas sobre proyectos reales.
- Reglas no declaradas: solo se lee un `MERGE` de un nodo con un mapa de propiedades literal, y solo se ven las restricciones escritas en los archivos leídos (no las creadas a mano en la base ni por un mapeador de objetos). Añadir una restricción sugerida falla si los datos ya tienen duplicados.

## 11. Declaración de uso de IA

Según las reglas del hackathon (desarrollo asistido por IA):

- **Herramientas usadas:** asistentes de programación con IA — Claude Code (Anthropic): código, pruebas, borradores de documentación; Kiro: desarrollo posterior (función de riesgo oculto, servidor MCP, informe HTML, este README); ChatGPT (OpenAI): revisión crítica de ideas y planes.
- **Qué hizo el autor:** eligió el concepto, tomó las decisiones de arquitectura, definió los requisitos de honestidad (estados, redacción de limitaciones), verificó los resultados contra el motor real y es responsable del proyecto final.
- **El producto en sí no usa LLM** y no necesita claves de API.

## 12. Licencia y materiales de terceros

El código del proyecto está bajo la licencia **MIT** (ver `LICENSE`). `vendor/relate-docs/` contiene materiales del proyecto Relate (Apache-2.0), copiados sin cambios para reproducibilidad. El nombre y las marcas de Relate se usan solo para identificar el producto con el que trabaja esta herramienta; este proyecto no es un producto de Neo4j ni está avalado por ella. La compilación WebAssembly de Relate en `third_party/relate-wasm/` es Apache-2.0 (ver su `NOTICE.md`). El analizador de JavaScript/TypeScript `tree-sitter` y sus gramáticas se instalan desde PyPI (MIT).
