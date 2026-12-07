"""Bucle básico del Patrón 1 (Tool Use) para el agente de ReviewIQ.

Equivalente directo de `01-tool-use/asistente_viaje.py` (`AsistenteViaje`):
    pregunta -> LLM -> tool_use -> ejecutar herramienta -> tool_result -> LLM -> respuesta

El modelo nunca ejecuta código ni inventa calificaciones por su cuenta: solo
solicita herramientas declaradas en `RegistroHerramientas` y `AgenteToolUse`
las valida, las ejecuta, registra todo en `Traza` y devuelve los resultados.
"""

from __future__ import annotations

import json
from typing import Any

from django.conf import settings
from google.genai import types

from backend.apps.agent.cliente import (
    ClienteLLM,
    llamadas_de,
    pensamientos_de,
    texto_de,
)
from backend.apps.agent.tools import RegistroHerramientas, crear_registro_herramientas
from backend.apps.agent.trace import Traza

PROMPT_SISTEMA = """Eres el asistente investigador de opiniones en YouTube de ReviewIQ.
Responde siempre en español, de forma clara, directa y sin emojis.

Reglas estrictas de comportamiento:
1. Tu único ámbito es analizar o comparar opiniones de productos, marcas, apps o servicios en YouTube.
2. Si la solicitud está incompleta (por ejemplo pide analizar o comparar sin indicar qué productos), pide al usuario la información faltante sin usar herramientas.
3. Si la solicitud está fuera de tu ámbito (ej. recetas, código, historia general), recházala con claridad sin usar herramientas.
4. Para analizar un producto:
   a) Llama a `buscar_videos_youtube` para encontrar videos en español con comentarios.
   b) Llama a `extraer_comentarios_youtube` sobre el mejor video encontrado. Si ese video tiene comentarios cerrados o pocos comentarios en español, prueba otro video de la búsqueda.
   c) Llama OBLIGATORIAMENTE a `clasificar_comentarios_reviewiq` enviando los textos extraídos para obtener sus estrellas reales (1 a 5) con el modelo entrenado. Nunca inventes estrellas ni porcentajes de memoria.
5. Si el servicio de predicción (`clasificar_comentarios_reviewiq`) falla o no está disponible, informa claramente el fallo al usuario y no inventes calificaciones."""

MENSAJE_TOPE = (
    'No pude terminar el análisis dentro del límite de {n} vueltas con herramientas. '
    'Intenta con una consulta más específica.'
)


def _a_part_function_response(llamada: Any, resultado: dict[str, Any]) -> types.Part:
    """Convierte el resultado interno de `RegistroHerramientas` en `Part.from_function_response`."""
    nombre = resultado['name']
    contenido = resultado['content']
    if resultado.get('is_error'):
        payload: dict[str, Any] = {
            'error': contenido,
            'error_type': resultado.get('error_type') or 'ToolError',
        }
    else:
        try:
            parsed = json.loads(contenido)
            payload = parsed if isinstance(parsed, dict) else {'result': parsed}
        except ValueError:
            payload = {'result': contenido}

    kwargs: dict[str, Any] = {'name': nombre, 'response': payload}
    call_id = getattr(llamada, 'id', None)
    if call_id:
        kwargs['id'] = call_id
    return types.Part.from_function_response(**kwargs)


class AgenteToolUse:
    """Agente basado en el Patrón 1 (Tool Use): el LLM pide herramientas y nuestro código las ejecuta."""

    def __init__(
        self,
        cliente: ClienteLLM | None = None,
        registro: RegistroHerramientas | None = None,
        traza: Traza | None = None,
        max_vueltas: int | None = None,
    ) -> None:
        self.cliente = cliente or ClienteLLM()
        self.registro = registro or crear_registro_herramientas()
        self.traza = traza or Traza()
        self.max_vueltas = max_vueltas or int(getattr(settings, 'REVIEWIQ_AGENT_MAX_STEPS', 6))

    def responder(self, pregunta: str) -> str:
        """Ejecuta el ciclo completo de Tool Use y devuelve la respuesta final en texto."""
        return self.ejecutar(pregunta)['respuesta']

    def ejecutar(self, pregunta: str) -> dict[str, Any]:
        """Ejecuta el ciclo de Tool Use y devuelve respuesta, métricas de uso y traza completa."""
        self.traza.entrada(pregunta)
        mensajes: list[Any] = [
            types.Content(role='user', parts=[types.Part.from_text(text=pregunta)])
        ]
        herramientas = self.registro.a_api()
        herramientas_ejecutadas: list[str] = []
        fallo_predictor = False

        for vuelta in range(1, self.max_vueltas + 1):
            self.traza.seccion(f'Vuelta {vuelta}: llamada al modelo')
            respuesta = self.cliente.completar(
                mensajes,
                sistema=PROMPT_SISTEMA,
                herramientas=herramientas,
            )
            for pensamiento in pensamientos_de(respuesta):
                self.traza.pensamiento(pensamiento)

            # Guardar el turno exacto del modelo en el historial antes de responder herramientas.
            if respuesta.content is not None:
                mensajes.append(respuesta.content)

            llamadas = llamadas_de(respuesta)
            if respuesta.stop_reason != 'tool_use' or not llamadas:
                texto_final = texto_de(respuesta)
                self.traza.respuesta(texto_final)
                return {
                    'status': 'prediction_service_error' if fallo_predictor else 'success',
                    'respuesta': texto_final,
                    'herramientas_ejecutadas': herramientas_ejecutadas,
                    'vueltas': vuelta,
                    'uso_llm': self.cliente.uso.a_dict(),
                    'traza': self.traza.a_lista(),
                }

            if texto_de(respuesta):
                self.traza.nota('Modelo:', texto_de(respuesta))
            if len(llamadas) > 1:
                self.traza.nota('Múltiples herramientas en un turno:', f'{len(llamadas)} llamadas')

            partes_respuesta: list[types.Part] = []
            for llamada in llamadas:
                resultado = self._ejecutar_llamada(llamada)
                herramientas_ejecutadas.append(resultado['name'])
                if resultado.get('error_type') == 'PredictorUnavailableError':
                    fallo_predictor = True
                partes_respuesta.append(_a_part_function_response(llamada, resultado))

            # Devolver todos los resultados juntos en el siguiente turno del usuario.
            mensajes.append(types.Content(role='user', parts=partes_respuesta))

        mensaje_tope = MENSAJE_TOPE.format(n=self.max_vueltas)
        self.traza.nota('Tope alcanzado:', f'{self.max_vueltas} vueltas sin respuesta final', es_error=True)
        self.traza.respuesta(mensaje_tope)
        return {
            'status': 'max_steps_reached',
            'respuesta': mensaje_tope,
            'herramientas_ejecutadas': herramientas_ejecutadas,
            'vueltas': self.max_vueltas,
            'uso_llm': self.cliente.uso.a_dict(),
            'traza': self.traza.a_lista(),
        }

    def _ejecutar_llamada(self, llamada: Any) -> dict[str, Any]:
        """Ejecuta una herramienta solicitada por el modelo y registra acción y observación."""
        nombre = getattr(llamada, 'name', '')
        args = dict(getattr(llamada, 'args', None) or getattr(llamada, 'input', None) or {})
        self.traza.accion(nombre, args)
        resultado = self.registro.resolver(llamada)
        self.traza.observacion(
            resultado['content'],
            es_error=bool(resultado.get('is_error', False)),
        )
        return resultado
