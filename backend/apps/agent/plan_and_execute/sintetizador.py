"""Sintetizador: redacta la respuesta final apoyándose solo en hallazgos reales.

Equivalente en ReviewIQ de `05-plan-and-execute/sintetizador.py`:
- Nunca inventa calificaciones ni porcentajes: recibe métricas calculadas de
  forma determinista por Python a partir del modelo ML entrenado y muestras
  reales de comentarios en español.
- Redacta conclusiones claras, breves y sin emojis.
"""

from __future__ import annotations

import json
from typing import Any

from backend.apps.agent.core import ClienteLLM, texto_de
from backend.apps.agent.plan_and_execute.estado_plan import EstadoPlan

PROMPT_SINTESIS = """Eres el sintetizador final de ReviewIQ.
Redacta un informe claro en español y SIN emojis basándote ÚNICAMENTE en las métricas reales del modelo de clasificación (1 a 5 estrellas) y las muestras de comentarios entregadas.

Reglas estrictas:
1. No inventes cifras ni modifiques los promedios o porcentajes que ya vienen calculados.
2. Si es un solo producto:
   - Indica el promedio real de estrellas y el porcentaje de opiniones positivas (4-5★) vs críticas (1-2★).
   - Resume los puntos fuertes y las quejas o problemas reales que mencionan los usuarios.
3. Si es una comparativa de dos productos:
   - Compara directamente sus calificaciones reales predichas, puntos a favor y debilidades de cada uno.
   - Señala cuál obtiene mejor recepción objetiva según los datos y por qué.
4. Si hubo algún video que falló o comentarios descartados por idioma, menciónalo brevemente en una nota de transparencia.
5. Sé concreto y directo (máximo 250 palabras)."""


class Sintetizador:
    """Convierte métricas reales del modelo ML y comentarios en un veredicto legible."""

    def __init__(self, cliente: ClienteLLM | None = None) -> None:
        self.cliente = cliente or ClienteLLM()

    def redactar(
        self,
        objetivo: str,
        resumenes_productos: list[dict[str, Any]],
        *,
        comparativa: dict[str, Any] | None = None,
        estado: EstadoPlan | None = None,
    ) -> str:
        """Redacta el veredicto final usando únicamente datos verificados."""
        bloque_datos = {
            'objetivo': objetivo,
            'productos': resumenes_productos,
            'comparativa': comparativa,
        }
        contexto_plan = f'\n\nNotas de ejecución del plan:\n{estado.hallazgos(max_caracteres=300)}' if estado else ''
        mensaje = (
            'Datos reales verificados (no alteres ninguna cifra):\n'
            f'{json.dumps(bloque_datos, ensure_ascii=False, indent=2)}'
            f'{contexto_plan}'
        )
        respuesta = self.cliente.completar(mensaje, sistema=PROMPT_SINTESIS)
        return texto_de(respuesta)
