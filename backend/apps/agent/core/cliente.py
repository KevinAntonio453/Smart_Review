"""Cliente desacoplado sobre el SDK de modelo de lenguaje (`google-genai`).

Equivalente en ReviewIQ de `comun/cliente.py` del repositorio de referencia:
- `completar(...)`    -> llamada con texto y, opcionalmente, declaraciones de herramientas
                         en modo manual (para el patrón Tool Use).
- `estructurado(...)` -> llamada que devuelve un objeto Pydantic validado.
- `Uso`               -> acumula llamadas y tokens consumidos.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import Any, TypeVar

from django.conf import settings
from google import genai
from google.genai import types
from pydantic import BaseModel

T = TypeVar('T', bound=BaseModel)

Mensajes = str | list[Any]
ESFUERZOS_VALIDOS = {'low': 256, 'medium': 1024, 'high': 4096}


def _thinking_config(esfuerzo: str | None) -> types.ThinkingConfig | None:
    """Traduce `low | medium | high` al presupuesto de razonamiento del SDK."""
    if not esfuerzo:
        return None
    nivel = esfuerzo.strip().lower()
    if nivel not in ESFUERZOS_VALIDOS:
        raise ValueError(f"Esfuerzo inválido '{esfuerzo}'. Usa: low, medium o high.")
    return types.ThinkingConfig(thinking_budget=ESFUERZOS_VALIDOS[nivel])


class LLMError(RuntimeError):
    """Error base al comunicarse con el proveedor de lenguaje."""


class LLMConfigError(LLMError):
    """Falta o es inválida la clave de configuración del modelo de lenguaje."""


class LLMAPIError(LLMError):
    """Error de red, cuota o respuesta inválida desde la API del modelo."""


@dataclass
class Uso:
    """Contador seguro ante hilos de llamadas y tokens consumidos."""

    llamadas: int = 0
    tokens_entrada: int = 0
    tokens_salida: int = 0
    por_modelo: dict[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self._lock = Lock()

    def registrar(self, modelo: str, usage_metadata: Any) -> None:
        """Suma las métricas de tokens reportadas en una respuesta."""
        entrada = int(getattr(usage_metadata, 'prompt_token_count', 0) or 0)
        salida = int(getattr(usage_metadata, 'candidates_token_count', 0) or 0)
        with self._lock:
            self.llamadas += 1
            self.tokens_entrada += entrada
            self.tokens_salida += salida
            self.por_modelo[modelo] = self.por_modelo.get(modelo, 0) + 1

    def a_dict(self) -> dict[str, Any]:
        """Devuelve un resumen serializable en JSON."""
        with self._lock:
            return {
                'llamadas': self.llamadas,
                'tokens_entrada': self.tokens_entrada,
                'tokens_salida': self.tokens_salida,
                'por_modelo': dict(self.por_modelo),
            }


@dataclass
class RespuestaLLM:
    """Respuesta normalizada con texto, pensamientos y llamadas a herramientas."""

    texto: str
    llamadas: list[Any] = field(default_factory=list)
    pensamientos: list[str] = field(default_factory=list)
    content: Any = None
    stop_reason: str = 'end_turn'
    modelo: str = ''


def texto_de(respuesta: RespuestaLLM) -> str:
    """Extrae el texto final de una `RespuestaLLM`."""
    return (respuesta.texto or '').strip()


def pensamientos_de(respuesta: RespuestaLLM) -> list[str]:
    """Devuelve los bloques de pensamiento resumidos, si existen."""
    return list(respuesta.pensamientos)


def llamadas_de(respuesta: RespuestaLLM) -> list[Any]:
    """Devuelve las llamadas a herramientas pedidas por el modelo."""
    return list(respuesta.llamadas)


def _normalizar_mensajes(mensajes: Mensajes) -> list[Any]:
    """Convierte texto simple o historial mixto al formato `contents` del SDK."""
    if isinstance(mensajes, str):
        return [types.Content(role='user', parts=[types.Part.from_text(text=mensajes)])]
    return list(mensajes)


def _construir_herramientas(herramientas: list[Any] | None) -> list[types.Tool] | None:
    """Convierte definiciones de herramientas en `types.Tool`."""
    if not herramientas:
        return None
    declaraciones = []
    for h in herramientas:
        if isinstance(h, types.FunctionDeclaration):
            declaraciones.append(h)
        elif isinstance(h, dict):
            declaraciones.append(types.FunctionDeclaration(**h))
        else:
            raise TypeError(f'Tipo de declaración de herramienta no soportado: {type(h).__name__}')
    return [types.Tool(function_declarations=declaraciones)]


def _parsear_respuesta(respuesta: Any, modelo: str) -> RespuestaLLM:
    """Extrae texto, pensamientos, llamadas a herramientas y `content` original."""
    textos: list[str] = []
    pensamientos: list[str] = []
    llamadas: list[Any] = []
    raw_content = None

    candidates = getattr(respuesta, 'candidates', None) or []
    if candidates:
        raw_content = getattr(candidates[0], 'content', None)
        parts = getattr(raw_content, 'parts', None) or []
        for part in parts:
            fc = getattr(part, 'function_call', None)
            if fc is not None:
                llamadas.append(fc)
                continue
            part_text = getattr(part, 'text', None)
            if part_text:
                if getattr(part, 'thought', False):
                    pensamientos.append(part_text.strip())
                else:
                    textos.append(part_text)

    if not textos and not llamadas:
        fallback_text = getattr(respuesta, 'text', None)
        if fallback_text:
            textos.append(fallback_text)

    if not llamadas:
        extra_calls = getattr(respuesta, 'function_calls', None) or []
        llamadas.extend(extra_calls)

    stop_reason = 'tool_use' if llamadas else 'end_turn'
    return RespuestaLLM(
        texto='\n'.join(textos).strip(),
        llamadas=llamadas,
        pensamientos=pensamientos,
        content=raw_content,
        stop_reason=stop_reason,
        modelo=modelo,
    )


class ClienteLLM:
    """Envoltura delgada del SDK con la misma interfaz que `comun/cliente.py`."""

    def __init__(
        self,
        api_key: str | None = None,
        modelo: str | None = None,
        modelo_rapido: str | None = None,
        esfuerzo: str | None = None,
    ) -> None:
        self.api_key = (
            api_key if api_key is not None else getattr(settings, 'GEMINI_API_KEY', '')
        ).strip()
        self.modelo = (
            modelo if modelo is not None else getattr(settings, 'GEMINI_MODEL', 'gemini-2.5-flash')
        ).strip() or 'gemini-2.5-flash'
        self.modelo_rapido = (
            modelo_rapido
            if modelo_rapido is not None
            else getattr(settings, 'GEMINI_FAST_MODEL', self.modelo)
        ).strip() or self.modelo
        raw_esfuerzo = (
            esfuerzo if esfuerzo is not None else getattr(settings, 'GEMINI_EFFORT', 'medium')
        ).strip().lower()
        self.esfuerzo = raw_esfuerzo if raw_esfuerzo in ESFUERZOS_VALIDOS else 'medium'
        self.uso = Uso()
        self._client: genai.Client | None = None

    def _get_client(self) -> genai.Client:
        if not self.api_key:
            raise LLMConfigError('La clave de API del modelo de lenguaje no está configurada en backend/.env.')
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        return self._client

    def completar(
        self,
        mensajes: Mensajes,
        *,
        sistema: str | None = None,
        herramientas: list[Any] | None = None,
        modelo: str | None = None,
        esfuerzo: str | None = None,
        temperatura: float = 0.2,
        max_tokens: int = 4096,
    ) -> RespuestaLLM:
        """Envía mensajes al modelo y devuelve una `RespuestaLLM` (texto o `tool_use`)."""
        modelo_activo = (modelo or self.modelo).strip()
        config_kwargs: dict[str, Any] = {
            'temperature': temperatura,
            'max_output_tokens': max_tokens,
        }
        thinking = _thinking_config(esfuerzo or self.esfuerzo)
        if thinking is not None:
            config_kwargs['thinking_config'] = thinking
        if sistema:
            config_kwargs['system_instruction'] = sistema

        tools = _construir_herramientas(herramientas)
        if tools:
            config_kwargs['tools'] = tools
            # Desactivar ejecución automática para que nuestro ciclo Tool Use controle y registre todo.
            config_kwargs['automatic_function_calling'] = types.AutomaticFunctionCallingConfig(
                disable=True
            )

        try:
            respuesta = self._get_client().models.generate_content(
                model=modelo_activo,
                contents=_normalizar_mensajes(mensajes),
                config=types.GenerateContentConfig(**config_kwargs),
            )
        except LLMError:
            raise
        except Exception as exc:
            raise LLMAPIError(f'Error al llamar al modelo ({modelo_activo}): {exc}') from exc

        self.uso.registrar(modelo_activo, getattr(respuesta, 'usage_metadata', None))
        return _parsear_respuesta(respuesta, modelo_activo)

    def estructurado(
        self,
        esquema: type[T],
        mensajes: Mensajes,
        *,
        sistema: str | None = None,
        modelo: str | None = None,
        esfuerzo: str | None = None,
        temperatura: float = 0.1,
        max_tokens: int = 2048,
    ) -> T:
        """Devuelve la respuesta validada directamente contra un esquema Pydantic."""
        modelo_activo = (modelo or self.modelo).strip()
        config_kwargs: dict[str, Any] = {
            'temperature': temperatura,
            'max_output_tokens': max_tokens,
            'response_mime_type': 'application/json',
            'response_schema': esquema,
        }
        thinking = _thinking_config(esfuerzo or self.esfuerzo)
        if thinking is not None:
            config_kwargs['thinking_config'] = thinking
        if sistema:
            config_kwargs['system_instruction'] = sistema

        try:
            respuesta = self._get_client().models.generate_content(
                model=modelo_activo,
                contents=_normalizar_mensajes(mensajes),
                config=types.GenerateContentConfig(**config_kwargs),
            )
        except LLMError:
            raise
        except Exception as exc:
            raise LLMAPIError(f'Error en salida estructurada del modelo ({modelo_activo}): {exc}') from exc

        self.uso.registrar(modelo_activo, getattr(respuesta, 'usage_metadata', None))

        parsed = getattr(respuesta, 'parsed', None)
        if isinstance(parsed, esquema):
            return parsed

        texto = getattr(respuesta, 'text', None) or ''
        if not texto.strip():
            raise LLMAPIError('El modelo devolvió una respuesta estructurada vacía.')
        try:
            return esquema.model_validate_json(texto)
        except Exception as exc:
            raise LLMAPIError(f'No se pudo validar el JSON contra {esquema.__name__}: {exc}') from exc
