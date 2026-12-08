# Informe Técnico — Fase 2: Agente Investigador de Opiniones en YouTube (ReviewIQ)

## 1. Identificación del Proyecto Base
- **Proyecto base (Primer Parcial):** ReviewIQ (commit base `12818d6`, arquitectura Django/DRF + `ml/` + React/Vite).
- **Integración con el modelo del primer parcial:** El agente reutiliza de forma directa el predictor entrenado de 1 a 5 estrellas mediante la función compartida `predecir_por_lote()` en `backend/apps/predictions/services.py` (la misma que alimenta `POST /api/v1/predict/batch/`). No se reentrenó ni alteró el pipeline NLP/ML existente.

## 2. Arquitectura y Flujo del Agente (`backend/apps/agent/`)

El módulo se estructuró separando la infraestructura compartida y cada patrón agéntico en su propia carpeta:

- `core/` (`cliente.py`, `tools.py`, `trace.py`): adaptador LLM (`ClienteLLM`), catálogo de herramientas validadas con Pydantic (`RegistroHerramientas`) y registro cronológico thread-safe (`Traza`).
- `tool_use/` (`tool_agent.py`): bucle ReAct directo (`AgenteToolUse`) usado como baseline de consola en `main.py`.
- `plan_and_execute/` (`estado_plan.py`, `planificador.py`, `sintetizador.py`): evaluación previa (`AnalisisSolicitud`), planificación acotada (`PlanPropuesto`), replanificación ante fallos (`DecisionReplan`) y síntesis final sobre métricas reales.
- `paralelizacion/` (`ejecutor.py`, `agregador.py`): ejecución concurrente con `ThreadPoolExecutor` y cálculo determinista en Python puro (`agregar_metricas_producto`, `construir_comparativa`).

```mermaid
flowchart LR
    U["Consulta del usuario"] --> EV["Planificador: evaluar_solicitud (Gemini estructurado)"]
    EV -->|incompleta / fuera_de_alcance| RC["Respuesta controlada sin herramientas"]
    EV -->|investigacion_simple / comparativa| PL["Planificador: planificar (max 6 pasos)"]
    PL --> EX["Ejecutor paralelo (ThreadPoolExecutor)"]
    subgraph Rama["Por cada producto (Tool Use + Pydantic)"]
        T1["buscar_videos_youtube (API v3, es)"] --> T2["extraer_comentarios_youtube (filtro lingua es)"]
        T2 -->|commentsDisabled / 0 validos| RP["Planificador: replanificar y saltar al siguiente video"]
        RP --> T2
        T2 --> T3["clasificar_comentarios_reviewiq (modelo ML 1-5)"]
    end
    EX --> Rama
    Rama --> AG["Agregador determinista (promedio, distribucion, comparativa)"]
    AG --> SN["Sintetizador (Gemini texto)"]
    SN --> UI["API /api/v1/agent/query/ + React #/youtube + Traza"]
```

## 3. Justificación de los Patrones Agénticos Seleccionados

1. **Tool Use (`core/tools.py`, `tool_use/tool_agent.py`):**
   - El LLM nunca inventa estadísticas ni accede directamente a la red o al modelo ML. Solicita herramientas tipadas con esquemas Pydantic (`buscar_videos_youtube`, `extraer_comentarios_youtube`, `clasificar_comentarios_reviewiq`), lo que garantiza validación estricta de límites (`max_videos <= 3`, `max_comentarios <= 50`, `textos <= 100`).
2. **Plan-and-Execute (`plan_and_execute/`):**
   - **Evaluación previa (`evaluar_solicitud`):** evita gastar cuota de YouTube Data API v3 y cómputo ML cuando la consulta es incompleta o ajena al dominio.
   - **Replanificación (`replanificar`):** si un video tiene comentarios deshabilitados (`YouTubeCommentsDisabledError`) o carece de comentarios en español tras el filtrado con `lingua`, el agente ajusta el plan y continúa con el siguiente candidato encontrado.
   - **Síntesis separada (`Sintetizador`):** redacta conclusiones exclusivamente a partir de las cifras calculadas por el agregador determinista.
3. **Paralelización (`paralelizacion/`):**
   - En consultas comparativas (dos productos), `Ejecutor` lanza ambas investigaciones simultáneamente mediante `ThreadPoolExecutor`, reduciendo el tiempo de espera de reloj respecto a una ejecución secuencial y reportando `tiempo_reloj_ms`, `tiempo_secuencial_estimado_ms` y `tiempo_ahorrado_ms` en la traza y en la interfaz `#/youtube`.

## 4. Límites Operativos y Control de Cuota
- `REVIEWIQ_AGENT_MAX_VIDEOS = 3` (límite de videos por búsqueda en YouTube).
- `REVIEWIQ_AGENT_MAX_COMMENTS = 25` (comentarios en español por video, dentro del lote máximo de 100 textos de `predecir_por_lote`).
- `REVIEWIQ_AGENT_MAX_STEPS = 6` (tope máximo de pasos del plan).
- Caché TTL en `youtube_api.py` y filtro de idioma estricto a español con `lingua-language-detector`.

## 5. Matriz de Pruebas (5 Escenarios Obligatorios)

Todos los escenarios están automatizados con mocks deterministas en `tests/test_agent.py` y verificables en vivo desde `#/youtube`:

| # | Escenario | Flujo / Patrón activado | Resultado esperado y verificado | Prueba automatizada |
|---|---|---|---|---|
| 1 | Solicitud válida de 1 producto | Tool Use + Plan-and-Execute + modelo ML | Busca videos en español, filtra comentarios, clasifica 1-5 estrellas con `predecir_por_lote`, calcula promedio y distribución determinista | `test_investigacion_simple_replanifica_en_video_cerrado_y_agrega_metricas` |
| 2 | Solicitud comparativa de 2 productos | Plan-and-Execute + Paralelización | Lanza 2 hilos en `ThreadPoolExecutor`, registra ahorro de tiempo, compara promedios y determina `ganador_estrellas` | `test_comparativa_paralela_dos_productos` |
| 3 | Solicitud incompleta | Evaluación previa (`needs_input`) | Responde pidiendo el dato faltante sin invocar herramientas de YouTube ni ML | `test_rutas_controladas_incompleta_y_fuera_de_alcance` |
| 4 | Solicitud fuera de alcance | Evaluación previa (`out_of_scope`) | Rechaza con claridad explicando el ámbito de ReviewIQ sin invocar herramientas | `test_rutas_controladas_incompleta_y_fuera_de_alcance` |
| 5 | Fallo del servicio de predicción | Manejo de `PredictorUnavailableError` | Aborta sin inventar calificaciones, registra el error en `Traza` y devuelve estado `prediction_service_error` (HTTP 503) | `test_predictor_no_disponible_aborta_sin_inventar` y `test_endpoint_validacion_y_estados` |

### Resultados de verificación automatizada
- `.\.venv\Scripts\python.exe manage.py check`: `System check identified no issues (0 silenced).`
- `$env:USE_SQLITE='1'; .\.venv\Scripts\python.exe manage.py test tests.test_api tests.test_youtube tests.test_agent -v 2`: **21 pruebas aprobadas** (`OK`).
- `cd frontend && npm run build && npm run lint`: compilación Vite/TypeScript exitosa (`40 modules transformed`) y `0` errores de linter.

## 6. Declaración de Uso de Asistentes de IA
Durante el desarrollo de la Fase 2 se utilizaron herramientas de asistencia de IA para apoyar el diseño modular de los patrones agénticos, la refactorización de las vistas REST, la interfaz React de observabilidad (`YouTubePage.tsx`), la redacción de pruebas unitarias con mocks y la documentación técnica. Toda la arquitectura, los prompts, las pruebas automatizadas y las verificaciones en entorno local fueron revisadas y validadas directamente sobre el repositorio.
