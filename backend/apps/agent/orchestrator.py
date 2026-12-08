"""Orquestador principal de ReviewIQ: combina Tool Use + Plan-and-Execute + Paralelización.

Equivalente en ReviewIQ de `05-plan-and-execute/agente_plan_ejecucion.py`:
    evaluar solicitud -> planificar -> ejecutar en paralelo (replanificando si falla) -> sintetizar

Garantiza límites estrictos, trazabilidad completa (`Traza`) y manejo claro de
errores si el servicio de predicción (`model_service`) no está disponible.
"""

from __future__ import annotations

from typing import Any

from backend.apps.agent.core import (
    ClienteLLM,
    LLMError,
    PredictorUnavailableError,
    RegistroHerramientas,
    Traza,
    crear_registro_herramientas,
)
from backend.apps.agent.paralelizacion.ejecutor import Ejecutor, HerramientaFalloError
from backend.apps.agent.plan_and_execute.estado_plan import EstadoPlan
from backend.apps.agent.plan_and_execute.planificador import Planificador
from backend.apps.agent.plan_and_execute.sintetizador import Sintetizador


class AgenteReviewIQ:
    """Une Planificador, Ejecutor paralelo, Sintetizador y Traza en un flujo único."""

    def __init__(
        self,
        cliente: ClienteLLM | None = None,
        registro: RegistroHerramientas | None = None,
        traza: Traza | None = None,
    ) -> None:
        self.cliente = cliente or ClienteLLM()
        self.registro = registro or crear_registro_herramientas()
        self.traza = traza or Traza()
        self.planificador = Planificador(cliente=self.cliente, registro=self.registro)
        self.ejecutor = Ejecutor(
            registro=self.registro,
            planificador=self.planificador,
            traza=self.traza,
        )
        self.sintetizador = Sintetizador(cliente=self.cliente)

    def resolver(self, consulta: str) -> dict[str, Any]:
        """Ejecuta todo el ciclo agéntico y devuelve respuesta verificable, métricas y traza."""
        consulta_limpia = (consulta or '').strip()
        self.traza.entrada(consulta_limpia)

        # 1. Evaluación previa antes de gastar cuota de YouTube o ML
        self.traza.seccion('Evaluación de solicitud')
        try:
            analisis = self.planificador.evaluar_solicitud(consulta_limpia)
        except LLMError as exc:
            mensaje_err = f'No se pudo interpretar la consulta con el modelo de lenguaje: {exc}'
            self.traza.nota('Error LLM:', mensaje_err, es_error=True)
            return self._respuesta_controlada('llm_error', 'error', mensaje_err)

        self.traza.nota(
            'Ruta seleccionada:',
            f'{analisis.tipo} | productos={analisis.productos}',
            datos=analisis.model_dump(),
        )

        if analisis.tipo == 'incompleta':
            mensaje = analisis.mensaje_usuario or 'Por favor indica el producto o tema que deseas analizar en YouTube.'
            self.traza.respuesta(mensaje)
            return self._respuesta_controlada('needs_input', analisis.tipo, mensaje)

        if analisis.tipo == 'fuera_de_alcance':
            mensaje = analisis.mensaje_usuario or (
                'Solo puedo analizar o comparar opiniones de productos, marcas o apps en YouTube dentro de ReviewIQ.'
            )
            self.traza.respuesta(mensaje)
            return self._respuesta_controlada('out_of_scope', analisis.tipo, mensaje)

        # 2. Planificación inicial
        self.traza.seccion('Planificador (Plan-and-Execute)')
        estado = EstadoPlan(objetivo=consulta_limpia)
        try:
            pasos = self.planificador.planificar(consulta_limpia, analisis)
        except LLMError as exc:
            mensaje_err = f'No se pudo generar el plan de ejecución: {exc}'
            self.traza.nota('Error Planificador:', mensaje_err, es_error=True)
            return self._respuesta_controlada('llm_error', analisis.tipo, mensaje_err)

        estado.agregar_pasos(pasos)
        self.traza.nota('Plan inicial:', '\n' + estado.texto_plan(), datos=estado.a_lista())

        # 3. Ejecución paralela + Replanificación ante fallos + Modelo ML
        try:
            resultado_exec = self.ejecutor.ejecutar_productos(analisis.productos, estado=estado)
        except PredictorUnavailableError as exc:
            mensaje_err = (
                'El servicio de predicción de estrellas de ReviewIQ no está disponible en este momento; '
                'no se emitieron calificaciones para evitar datos inventados.'
            )
            self.traza.nota('Fallo del predictor:', str(exc), es_error=True)
            self.traza.respuesta(mensaje_err)
            return self._respuesta_controlada(
                'prediction_service_error',
                analisis.tipo,
                mensaje_err,
                plan=estado.a_lista(),
            )
        except HerramientaFalloError as exc:
            mensaje_err = f'No se pudo completar la consulta en YouTube: {exc}'
            self.traza.nota('Fallo en herramientas:', str(exc), es_error=True)
            self.traza.respuesta(mensaje_err)
            return self._respuesta_controlada(
                'youtube_error',
                analisis.tipo,
                mensaje_err,
                plan=estado.a_lista(),
            )

        # 4. Síntesis final usando únicamente métricas reales
        self.traza.seccion('Sintetizador')
        try:
            texto_final = self.sintetizador.redactar(
                consulta_limpia,
                resultado_exec['productos'],
                comparativa=resultado_exec['comparativa'],
                estado=estado,
            )
        except LLMError as exc:
            # Si fallara el último texto del LLM, entregamos un resumen seguro con los datos reales ya calculados.
            self.traza.nota('Aviso Síntesis:', f'Fallo al redactar con LLM ({exc}); usando resumen directo.', es_error=True)
            texto_final = ' | '.join(
                f"{m['producto']}: {m['promedio_estrellas']}★ promedio sobre {m['total_comentarios']} comentarios en español"
                for m in resultado_exec['productos']
            )

        self.traza.respuesta(texto_final)
        return {
            'status': 'success',
            'tipo_flujo': analisis.tipo,
            'respuesta': texto_final,
            'plan': estado.a_lista(),
            'replanificaciones': estado.replanificaciones,
            'metricas_productos': resultado_exec['productos'],
            'comparativa': resultado_exec['comparativa'],
            'paralelizacion': resultado_exec['paralelizacion'],
            'uso_llm': self.cliente.uso.a_dict(),
            'traza': self.traza.a_lista(),
        }

    def _respuesta_controlada(
        self,
        status: str,
        tipo_flujo: str,
        mensaje: str,
        plan: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        return {
            'status': status,
            'tipo_flujo': tipo_flujo,
            'respuesta': mensaje,
            'plan': plan or [],
            'replanificaciones': 0,
            'metricas_productos': [],
            'comparativa': None,
            'paralelizacion': None,
            'uso_llm': self.cliente.uso.a_dict(),
            'traza': self.traza.a_lista(),
        }
