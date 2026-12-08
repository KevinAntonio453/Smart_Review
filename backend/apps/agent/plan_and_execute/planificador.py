"""Planificador y replanificador del patrón Plan-and-Execute.

Equivalente en ReviewIQ de `05-plan-and-execute/planificador_pasos.py`:
- `evaluar_solicitud`: filtra consultas incompletas o fuera de alcance antes de gastar cuota.
- `planificar`: arma el plan inicial usando el modelo principal.
- `replanificar`: ajusta los pasos pendientes con el modelo rápido si falla un video.
"""

from __future__ import annotations

from typing import Any

from django.conf import settings

from backend.apps.agent.core import (
    ClienteLLM,
    LLMError,
    RegistroHerramientas,
    crear_registro_herramientas,
)
from backend.apps.agent.plan_and_execute.estado_plan import (
    AnalisisSolicitud,
    DecisionReplan,
    EstadoPlan,
    FiltroComentariosRelevantes,
    PlanPropuesto,
)

PROMPT_EVALUACION = """Eres el módulo de análisis previo de ReviewIQ.
Tu único ámbito es analizar o comparar opiniones de productos, marcas, apps o servicios usando videos y comentarios de YouTube clasificados con nuestro modelo de estrellas.

Clasifica estrictamente la solicitud del usuario:
- `investigacion_simple`: menciona claramente 1 producto, marca, app o servicio concreto (ej. "¿Qué opina la gente de Bambu Lab A1?").
- `comparativa`: menciona claramente 2 productos, marcas o apps concretos para comparar (ej. "Compara Bambu Lab A1 vs Creality K1").
- `incompleta`: expresa intención de analizar o comparar en YouTube pero falta especificar el producto o falta el segundo producto en una comparativa (ej. "Quiero comparar la Creality K1" o "Analiza opiniones en YouTube"). En `mensaje_usuario` formula una pregunta corta pidiendo exactamente el dato que falta.
- `fuera_de_alcance`: pide algo ajeno a opinar o comparar productos/servicios en YouTube (ej. recetas, código, historia, matemáticas). En `mensaje_usuario` explica con claridad y sin emojis que solo analizas opiniones en YouTube dentro de ReviewIQ.

No inventes productos que el usuario no haya nombrado."""

PROMPT_PLAN = """Eres el planificador del agente investigador ReviewIQ.
Escribe un plan ordenado de pasos concretos (máximo {max_pasos} pasos) usando únicamente estas capacidades disponibles:
{catalogo}

Reglas:
- Si es 1 producto: incluir búsqueda de videos en español, extracción con filtro de idioma y clasificación de estrellas con ReviewIQ.
- Si son 2 productos: planificar la investigación paralela de ambos productos con YouTube + ReviewIQ antes de comparar.
- Cada paso debe ser una frase breve, clara y accionable."""

PROMPT_REPLAN = """Eres el replanificador de ReviewIQ.
Acabas de observar un resultado o fallo al ejecutar un paso (por ejemplo, comentarios deshabilitados o sin comentarios en español).
Decide una sola acción:
- `continuar`: si el resto del plan sigue bien.
- `modificar`: si el paso falló y conviene reemplazar los pasos pendientes por una alternativa concreta (ej. probar el siguiente video de la lista encontrada).
- `terminar`: si ya existen datos suficientes para responder al usuario.

Justifica tu decisión en una frase clara y sin emojis."""

PROMPT_FILTRO_COMENTARIOS = """Eres el filtro de calidad de comentarios de ReviewIQ.
Recibirás el nombre de un producto y una lista numerada de comentarios de YouTube en español.

Tu tarea es devolver ÚNICAMENTE los índices (base 0) de los comentarios que aportan una opinión o experiencia real sobre el producto (calidad, fallas, ventajas, rendimiento, precio o comparación práctica).

EXCLUYE estrictamente:
- Elogios o agradecimientos al video, a la review, a la edición o al creador (ej. "muy buena review", "completo análisis", "buen video").
- Preguntas al youtuber sin opinión propia sobre el producto (ej. "¿cuántas horas llevas?", "¿dónde lo compro?").
- Personas que aún NO han probado el producto ni dan valoración todavía (ej. "esperando la mía", "mañana llega", "pensando en comprarlo", "acabo de comprarla, a ver qué tal").
- Saludos, chistes o conversación sobre otros temas del video.

Acepta únicamente comentarios donde ya exista una valoración o experiencia concreta (positiva, neutra o crítica) tras usar o evaluar el producto."""


class Planificador:
    """Evalúa solicitudes, elabora el plan inicial y reajusta pasos ante fallos."""

    def __init__(
        self,
        cliente: ClienteLLM | None = None,
        registro: RegistroHerramientas | None = None,
    ) -> None:
        self.cliente = cliente or ClienteLLM()
        reg = registro or crear_registro_herramientas()
        self.catalogo = '\n'.join(
            f"- {h['name']}: {h['description']}" for h in reg.a_api()
        )

    def evaluar_solicitud(self, objetivo: str) -> AnalisisSolicitud:
        """Decide antes de gastar cuota si la consulta es válida, incompleta o fuera de alcance."""
        return self.cliente.estructurado(
            AnalisisSolicitud,
            f'Solicitud del usuario: {objetivo}',
            sistema=PROMPT_EVALUACION,
            modelo=self.cliente.modelo_rapido,
            esfuerzo='low',
        )

    def planificar(self, objetivo: str, analisis: AnalisisSolicitud) -> list[str]:
        """Genera la lista ordenada de pasos para el plan inicial."""
        max_pasos = int(getattr(settings, 'REVIEWIQ_AGENT_MAX_STEPS', 6))
        mensaje = (
            f'Objetivo: {objetivo}\n'
            f'Tipo de tarea: {analisis.tipo}\n'
            f'Productos detectados: {analisis.productos}'
        )
        plan = self.cliente.estructurado(
            PlanPropuesto,
            mensaje,
            sistema=PROMPT_PLAN.format(max_pasos=max_pasos, catalogo=self.catalogo),
            modelo=self.cliente.modelo,
            esfuerzo=self.cliente.esfuerzo,
        )
        return plan.pasos[:max_pasos]

    def replanificar(self, estado: EstadoPlan, pasos_disponibles: int) -> DecisionReplan:
        """Evalúa el avance o un error ocurrido y decide continuar, modificar o terminar."""
        mensaje = (
            f'Objetivo: {estado.objetivo}\n\n'
            f'Plan actual:\n{estado.texto_plan()}\n\n'
            f'Hallazgos y errores observados:\n{estado.hallazgos(max_caracteres=500)}\n\n'
            f'Pasos restantes permitidos por el límite: {pasos_disponibles}.'
        )
        return self.cliente.estructurado(
            DecisionReplan,
            mensaje,
            sistema=PROMPT_REPLAN,
            modelo=self.cliente.modelo_rapido,
            esfuerzo='low',
        )

    def filtrar_comentarios_llm(
        self,
        producto: str,
        comentarios: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], int]:
        """Filtra semánticamente en 1 llamada LLM solo comentarios con opinión real del producto."""
        if not comentarios:
            return [], 0

        listado = '\n'.join(
            f"[{idx}] {(c.get('text') or '').strip()[:280]}"
            for idx, c in enumerate(comentarios)
        )
        mensaje = f'Producto evaluado: {producto}\n\nComentarios:\n{listado}'

        try:
            filtro = self.cliente.estructurado(
                FiltroComentariosRelevantes,
                mensaje,
                sistema=PROMPT_FILTRO_COMENTARIOS,
                modelo=self.cliente.modelo_rapido,
                esfuerzo='low',
                temperatura=0.0,
            )
        except LLMError:
            # Respaldo seguro ante error transitorio del filtro: conservar los comentarios recibidos.
            return list(comentarios), 0

        validos_idx = {i for i in filtro.indices_validos if 0 <= i < len(comentarios)}
        validos = [
            {**c, 'relevancia': 1.0}
            for idx, c in enumerate(comentarios)
            if idx in validos_idx
        ]
        descartados = len(comentarios) - len(validos)

        if not validos:
            # Si el filtro excluyó todo, conservar respaldo con peso reducido para no devolver vacío.
            return [{**c, 'relevancia': 0.5} for c in comentarios], 0

        return validos, descartados
