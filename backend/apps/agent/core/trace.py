"""Traza estructurada en JSON para observabilidad web y auditoría del agente.

Equivalente web de `comun/traza.py` del repositorio de referencia: conserva los
mismos eventos semánticos (sección, entrada, pensamiento, acción, observación,
nota y respuesta), pero los almacena en memoria de forma segura ante hilos
(para soportar Paralelización) y listos para serializarse hacia React y pruebas.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass
from threading import Lock
from typing import Any


@dataclass
class EventoTraza:
    """Evento individual registrado durante la ejecución del agente."""

    indice: int
    tipo: str
    etapa: str
    mensaje: str
    datos: Any = None
    es_error: bool = False
    timestamp_ms: float = 0.0

    def a_dict(self) -> dict[str, Any]:
        """Convierte el evento a un diccionario serializable en JSON."""
        return asdict(self)


class Traza:
    """Registra cronológicamente qué decide, ejecuta y observa el agente."""

    def __init__(self, activa: bool = True) -> None:
        self.activa = activa
        self._inicio = time.perf_counter()
        self._lock = Lock()
        self._etapa_actual = 'Inicio'
        self._eventos: list[EventoTraza] = []

    def _registrar(
        self,
        tipo: str,
        mensaje: str,
        *,
        datos: Any = None,
        es_error: bool = False,
        etapa: str | None = None,
    ) -> None:
        if not self.activa:
            return
        with self._lock:
            evento = EventoTraza(
                indice=len(self._eventos) + 1,
                tipo=tipo,
                etapa=etapa or self._etapa_actual,
                mensaje=mensaje,
                datos=datos,
                es_error=es_error,
                timestamp_ms=round((time.perf_counter() - self._inicio) * 1000, 2),
            )
            self._eventos.append(evento)

    def seccion(self, texto: str) -> None:
        """Marca el inicio de una nueva etapa (ej. Planificador, Ejecutor, Síntesis)."""
        with self._lock:
            self._etapa_actual = texto
        self._registrar('seccion', texto, etapa=texto)

    def entrada(self, texto: str) -> None:
        """Registra la consulta original del usuario."""
        self._registrar('entrada', texto)

    def pensamiento(self, texto: str) -> None:
        """Registra el razonamiento o justificación del modelo."""
        if texto:
            self._registrar('pensamiento', texto)

    def accion(self, nombre: str, entrada: Any = None) -> None:
        """Registra la herramienta invocada junto con sus argumentos validados."""
        detalle = '' if entrada is None else json.dumps(entrada, ensure_ascii=False, default=str)
        mensaje = f'{nombre}({detalle})' if detalle else nombre
        self._registrar('accion', mensaje, datos={'herramienta': nombre, 'argumentos': entrada})

    def observacion(
        self,
        texto: str,
        es_error: bool = False,
        limite: int = 600,
        datos: Any = None,
    ) -> None:
        """Registra el resultado devuelto por una herramienta (o su error)."""
        recorte = texto if len(texto) <= limite else texto[:limite] + ' ...'
        self._registrar('observacion', recorte, datos=datos, es_error=es_error)

    def nota(
        self,
        etiqueta: str,
        texto: str = '',
        datos: Any = None,
        es_error: bool = False,
    ) -> None:
        """Registra eventos clave como Plan, Replanificador, Paralelización o Uso."""
        mensaje = f'{etiqueta} {texto}'.strip()
        self._registrar('nota', mensaje, datos=datos, es_error=es_error)

    def respuesta(self, texto: str, limite: int = 600) -> None:
        """Registra la respuesta final entregada al usuario."""
        recorte = texto if len(texto) <= limite else texto[:limite] + ' ...'
        self._registrar('respuesta', recorte)

    def a_lista(self) -> list[dict[str, Any]]:
        """Devuelve todos los eventos ordenados cronológicamente en formato JSON."""
        with self._lock:
            return [evento.a_dict() for evento in self._eventos]

    def resumen_errores(self) -> list[dict[str, Any]]:
        """Devuelve únicamente los eventos marcados con error."""
        with self._lock:
            return [evento.a_dict() for evento in self._eventos if evento.es_error]
