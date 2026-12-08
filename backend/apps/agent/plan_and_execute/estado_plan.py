"""Estado compartido del patrón Plan-and-Execute: esquemas, pasos hechos y pendientes.

Equivalente en ReviewIQ de `05-plan-and-execute/estado_plan.py`:
- Los esquemas Pydantic definen el contrato con el planificador y replanificador.
- `PasoPlan` y `EstadoPlan` mantienen el estado vivo de ejecución para la API y la UI.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field


class AnalisisSolicitud(BaseModel):
    """Clasificación previa de la consulta antes de ejecutar herramientas."""

    tipo: Literal['investigacion_simple', 'comparativa', 'incompleta', 'fuera_de_alcance'] = Field(
        description=(
            'investigacion_simple: pide opiniones o análisis de 1 producto/marca/app en YouTube. '
            'comparativa: pide comparar exactamente 2 productos/marcas/apps en YouTube. '
            'incompleta: quiere investigar o comparar pero falta indicar algún producto o dato clave. '
            'fuera_de_alcance: no trata sobre analizar opiniones/productos en YouTube.'
        )
    )
    productos: list[str] = Field(
        default_factory=list,
        description='Lista limpia con 1 producto (investigacion_simple) o 2 productos (comparativa). Vacía en otros casos.',
    )
    mensaje_usuario: str = Field(
        default='',
        description=(
            'Solo para incompleta o fuera_de_alcance: pregunta breve pidiendo el dato faltante '
            'o rechazo cordial explicando el ámbito del agente. Vacío si es válida.'
        ),
    )


class PlanPropuesto(BaseModel):
    """Plan inicial ordenado generado por el planificador."""

    pasos: list[str] = Field(
        ...,
        min_length=1,
        max_length=6,
        description='Lista ordenada de pasos concretos de ejecución (entre 1 y 6).',
    )


class DecisionReplan(BaseModel):
    """Decisión del replanificador tras observar el resultado de un paso o un fallo."""

    accion: Literal['continuar', 'modificar', 'terminar'] = Field(
        description=(
            'continuar: el plan actual sigue siendo válido. '
            'modificar: un paso falló (ej. commentsDisabled) y se reemplazan los pendientes. '
            'terminar: ya hay información suficiente para responder.'
        )
    )
    motivo: str = Field(description='Una frase breve que justifica la decisión.')
    pasos_nuevos: list[str] = Field(
        default_factory=list,
        description="Solo cuando accion == 'modificar': pasos que reemplazan a los pendientes.",
    )


class FiltroComentariosRelevantes(BaseModel):
    """Índices de comentarios que expresan experiencia u opinión real sobre el producto."""

    indices_validos: list[int] = Field(
        default_factory=list,
        description=(
            'Índices (base 0) de comentarios donde el autor comparte experiencia de uso, '
            'opinión, ventajas o fallas del producto. Excluir elogios al video/review/creador, '
            'preguntas puras sin valoración y usuarios que aún esperan recibir el producto.'
        ),
    )


@dataclass
class PasoPlan:
    """Un paso del plan; `resultado` permanece en None hasta ejecutarse."""

    numero: int
    descripcion: str
    estado: Literal['pendiente', 'completado', 'fallido'] = 'pendiente'
    resultado: str | None = None

    def a_dict(self) -> dict[str, Any]:
        return {
            'numero': self.numero,
            'descripcion': self.descripcion,
            'estado': self.estado,
            'resultado': self.resultado,
        }


@dataclass
class EstadoPlan:
    """Objetivo general, pasos ejecutados con hallazgos y pasos pendientes."""

    objetivo: str
    pasos: list[PasoPlan] = field(default_factory=list)
    replanificaciones: int = 0

    def agregar_pasos(self, descripciones: list[str]) -> None:
        """Añade pasos pendientes numerados a continuación de los existentes."""
        for descripcion in descripciones:
            self.pasos.append(PasoPlan(len(self.pasos) + 1, descripcion))

    def hechos(self) -> list[PasoPlan]:
        """Pasos ya ejecutados (completados o marcados con error)."""
        return [p for p in self.pasos if p.resultado is not None]

    def pendientes(self) -> list[PasoPlan]:
        """Pasos aún pendientes de ejecución."""
        return [p for p in self.pasos if p.resultado is None]

    def siguiente(self) -> PasoPlan | None:
        """Primer paso pendiente, o None si el plan ya finalizó."""
        pendientes = self.pendientes()
        return pendientes[0] if pendientes else None

    def reemplazar_pendientes(self, descripciones: list[str]) -> None:
        """Conserva los pasos ya hechos y reemplaza los pendientes tras replanificar."""
        self.pasos = self.hechos()
        self.agregar_pasos(descripciones)
        self.replanificaciones += 1

    def texto_plan(self) -> str:
        """Representación legible del plan actual."""
        marcas = {'completado': '[OK]', 'fallido': '[ERROR]', 'pendiente': '[ ]'}
        return '\n'.join(f'  {marcas.get(p.estado, "[ ]")} {p.numero}. {p.descripcion}' for p in self.pasos)

    def hallazgos(self, max_caracteres: int | None = None) -> str:
        """Resume los resultados reales obtenidos hasta el momento."""
        bloques = []
        for p in self.hechos():
            resultado = p.resultado or ''
            if max_caracteres and len(resultado) > max_caracteres:
                resultado = resultado[:max_caracteres] + ' ...'
            bloques.append(f'Paso {p.numero} ({p.descripcion}):\n{resultado}')
        return '\n\n'.join(bloques) or '(todavía no hay hallazgos)'

    def a_lista(self) -> list[dict[str, Any]]:
        """Serializa el plan completo para devolverlo en la API y mostrarlo en React."""
        return [p.a_dict() for p in self.pasos]
