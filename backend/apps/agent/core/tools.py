"""Catálogo de herramientas validadas con Pydantic para el agente de ReviewIQ.

Equivalente unificado de `comun/herramientas.py` y `herramientas_viaje.py` del
repositorio de referencia:
- Cada herramienta define un esquema Pydantic que valida argumentos y límites.
- `RegistroHerramientas` ejecuta la función Python real, captura errores sin
  tumbar al agente y devuelve un bloque estructurado para el ciclo Tool Use.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from django.conf import settings
from pydantic import BaseModel, Field, ValidationError

from backend.apps.predictions.services import predecir_por_lote
from backend.apps.reviewiq.youtube_api import buscar_videos_youtube_api
from backend.apps.reviewiq.youtube_scraper import extraer_comentarios_youtube_detalle


class PredictorUnavailableError(RuntimeError):
    """El modelo entrenado de ReviewIQ no está disponible para clasificar."""


# ---------------------------------------------------------------------- #
# Esquemas Pydantic de validación y límites estrictos
# BaseModel + Field cumplen dos roles a la vez:
# 1) Generan automáticamente el esquema JSON que lee el LLM para saber qué
#    parámetros enviar y qué restricciones existen (reemplaza diccionarios largos).
# 2) Valida tipos, obligatorios (...) y topes (ge/le, min_length/max_length)
#    antes de ejecutar cualquier función real del sistema.
# ---------------------------------------------------------------------- #
MAX_VIDEOS_CONFIG = max(1, int(getattr(settings, 'REVIEWIQ_AGENT_MAX_VIDEOS', 3)))
MAX_COMENTARIOS_CONFIG = max(5, int(getattr(settings, 'REVIEWIQ_AGENT_MAX_COMMENTS', 25)))


class BuscarVideosInput(BaseModel):
    """Argumentos validados para buscar videos en español en YouTube."""

    consulta: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description='Nombre del producto, marca o tema a buscar en YouTube en español.',
    )
    max_videos: int = Field(
        default=min(2, MAX_VIDEOS_CONFIG),
        ge=1,
        le=MAX_VIDEOS_CONFIG,
        description=f'Cantidad máxima de videos a devolver (entre 1 y {MAX_VIDEOS_CONFIG}).',
    )


class ExtraerComentariosInput(BaseModel):
    """Argumentos validados para extraer comentarios filtrados a español."""

    video_id: str = Field(
        ...,
        min_length=5,
        max_length=200,
        description='ID de 11 caracteres o URL completa del video de YouTube.',
    )
    max_comentarios: int = Field(
        default=MAX_COMENTARIOS_CONFIG,
        ge=5,
        le=MAX_COMENTARIOS_CONFIG,
        description=f'Cantidad máxima de comentarios en español a extraer (entre 5 y {MAX_COMENTARIOS_CONFIG}).',
    )


class ClasificarComentariosInput(BaseModel):
    """Argumentos validados para clasificar un lote de comentarios con ReviewIQ."""

    textos: list[str] = Field(
        ...,
        min_length=1,
        max_length=100,
        description='Lista de comentarios en español a clasificar de 1 a 5 estrellas (máximo 100).',
    )


# ---------------------------------------------------------------------- #
# Funciones reales ejecutadas por las herramientas
# ---------------------------------------------------------------------- #
def buscar_videos_youtube(consulta: str, max_videos: int = 2) -> dict[str, Any]:
    """Busca videos públicos en español sobre un producto o tema y verifica comentarios."""
    tope = min(int(max_videos), int(getattr(settings, 'REVIEWIQ_AGENT_MAX_VIDEOS', 3)))
    videos = buscar_videos_youtube_api(query=consulta, max_results=tope, lang='es')
    return {
        'consulta': consulta,
        'total_encontrados': len(videos),
        'videos': videos,
    }


def extraer_comentarios_youtube(video_id: str, max_comentarios: int = 25) -> dict[str, Any]:
    """Descarga comentarios públicos de un video y filtra los que están en español."""
    tope = min(int(max_comentarios), int(getattr(settings, 'REVIEWIQ_AGENT_MAX_COMMENTS', 25)))
    detalle = extraer_comentarios_youtube_detalle(
        video_id,
        cantidad=tope,
        filtrar_espanol=True,
        allow_demo_fallback=False,
    )
    return {
        'video_id': detalle['video_id'],
        'fuente_extraccion': detalle['fuente_extraccion'],
        'total_crudos': detalle['total_crudos'],
        'descartados_idioma': detalle['descartados_idioma'],
        'total_espanol': len(detalle['comentarios']),
        'comentarios': [
            {
                'id': c.get('id', ''),
                'author': c.get('author', 'Usuario de YouTube'),
                'text': c.get('text', ''),
                'likes': int(c.get('likes') or 0),
            }
            for c in detalle['comentarios']
        ],
    }


def clasificar_comentarios_reviewiq(textos: list[str]) -> dict[str, Any]:
    """Clasifica un lote de comentarios usando el servicio oficial por lotes del primer parcial."""
    textos_limpios = [t.strip() for t in textos if isinstance(t, str) and t.strip()]
    if not textos_limpios:
        raise ValueError('Se requiere al menos un comentario de texto no vacío para clasificar.')

    try:
        lote = predecir_por_lote(textos_limpios)
    except Exception as exc:
        raise PredictorUnavailableError(
            f'El servicio de predicción de ReviewIQ no está disponible: {exc}'
        ) from exc

    predicciones = lote['predictions']
    model_id = predicciones[0]['model_id'] if predicciones else ''
    resultados = [
        {
            'texto': texto,
            'stars': int(pred['stars']),
            'probabilities': pred['probabilities'],
        }
        for texto, pred in zip(textos_limpios, predicciones)
    ]
    return {
        'model_id': model_id,
        'total_clasificados': lote['count'],
        'total_inference_ms': round(float(lote['total_inference_ms']), 2),
        'predicciones': resultados,
    }


# ---------------------------------------------------------------------- #
# Contrato y Registro de Herramientas (espejo de comun/herramientas.py)
# ---------------------------------------------------------------------- #
@dataclass
class Herramienta:
    """Una función Python validada con Pydantic y descrita para el modelo LLM."""

    nombre: str
    descripcion: str
    funcion: Callable[..., Any]
    esquema: type[BaseModel]

    def a_api(self) -> dict[str, Any]:
        """Devuelve la definición compatible con `FunctionDeclaration` de Gemini."""
        return {
            'name': self.nombre,
            'description': self.descripcion,
            # Pydantic convierte los campos y límites de la clase en JSON Schema oficial.
            'parameters_json_schema': self.esquema.model_json_schema(),
        }

    def ejecutar(self, entrada: dict[str, Any]) -> str:
        """Valida los argumentos con Pydantic, llama a la función y devuelve JSON."""
        # Pydantic verifica tipos y límites antes de tocar la API de YouTube o el modelo ML.
        validado = self.esquema.model_validate(entrada)
        # model_dump() entrega los argumentos ya validados como diccionario limpio para **kwargs.
        resultado = self.funcion(**validado.model_dump())
        if isinstance(resultado, str):
            return resultado
        return json.dumps(resultado, ensure_ascii=False, default=str)


class RegistroHerramientas:
    """Catálogo central de herramientas permitidas y ejecutables por el agente."""

    def __init__(self, herramientas: list[Herramienta]) -> None:
        self._por_nombre = {h.nombre: h for h in herramientas}

    def __contains__(self, nombre: str) -> bool:
        return nombre in self._por_nombre

    def nombres(self) -> list[str]:
        """Nombres de las herramientas registradas."""
        return list(self._por_nombre)

    def a_api(self) -> list[dict[str, Any]]:
        """Lista de definiciones para pasar al parámetro `herramientas` de `ClienteLLM`."""
        return [h.a_api() for h in self._por_nombre.values()]

    def ejecutar(self, nombre: str, entrada: dict[str, Any]) -> tuple[str, bool, str | None]:
        """Ejecuta una herramienta. Devuelve `(contenido, es_error, tipo_error)`."""
        herramienta = self._por_nombre.get(nombre)
        if herramienta is None:
            disponibles = ', '.join(self._por_nombre)
            return (
                f"La herramienta '{nombre}' no existe. Disponibles: {disponibles}.",
                True,
                'HerramientaDesconocida',
            )
        try:
            return herramienta.ejecutar(entrada), False, None
        except ValidationError as exc:
            # Si el LLM envió datos inválidos o fuera de límite, Pydantic los frena aquí
            # y devolvemos el error como texto para que el agente se corrija sin caer.
            return (
                f'Error de validación en argumentos de {nombre}: {exc}',
                True,
                'ValidationError',
            )
        except Exception as exc:
            return (
                f'Error al ejecutar {nombre}: {type(exc).__name__}: {exc}',
                True,
                type(exc).__name__,
            )

    def resolver(self, llamada: Any) -> dict[str, Any]:
        """Ejecuta una llamada de herramienta del LLM y construye el resultado estructurado."""
        nombre = getattr(llamada, 'name', '')
        raw_args = getattr(llamada, 'args', None) or getattr(llamada, 'input', None) or {}
        entrada = dict(raw_args)
        contenido, es_error, tipo_error = self.ejecutar(nombre, entrada)
        return resultado_herramienta(
            nombre=nombre,
            contenido=contenido,
            es_error=es_error,
            tipo_error=tipo_error,
            id_llamada=getattr(llamada, 'id', None),
        )


def resultado_herramienta(
    nombre: str,
    contenido: str,
    es_error: bool = False,
    tipo_error: str | None = None,
    id_llamada: str | None = None,
) -> dict[str, Any]:
    """Estructura uniforme del resultado devuelto tras ejecutar una herramienta."""
    return {
        'name': nombre,
        'id': id_llamada,
        'content': contenido,
        'is_error': es_error,
        'error_type': tipo_error,
    }


def crear_registro_herramientas() -> RegistroHerramientas:
    """Construye el catálogo oficial de las 3 herramientas del agente ReviewIQ."""
    return RegistroHerramientas([
        Herramienta(
            nombre='buscar_videos_youtube',
            descripcion=(
                'Busca videos en español en YouTube sobre un producto, marca o tema '
                'y verifica cuáles tienen comentarios públicos disponibles.'
            ),
            funcion=buscar_videos_youtube,
            esquema=BuscarVideosInput,
        ),
        Herramienta(
            nombre='extraer_comentarios_youtube',
            descripcion=(
                'Descarga comentarios públicos de un video de YouTube por su video_id o URL '
                'y filtra únicamente los comentarios escritos en español.'
            ),
            funcion=extraer_comentarios_youtube,
            esquema=ExtraerComentariosInput,
        ),
        Herramienta(
            nombre='clasificar_comentarios_reviewiq',
            descripcion=(
                'Clasifica un lote de comentarios en español usando el modelo entrenado de ReviewIQ, '
                'devolviendo estrellas predichas (1 a 5) y sus probabilidades.'
            ),
            funcion=clasificar_comentarios_reviewiq,
            esquema=ClasificarComentariosInput,
        ),
    ])
