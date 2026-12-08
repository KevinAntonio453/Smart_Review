"""Ejecutor concurrente (Patrón Paralelización + ejecución de Plan-and-Execute).

Equivalente en ReviewIQ de `05-plan-and-execute/ejecutor.py` y
`08-paralelizacion/revisores.py`:
- Ejecuta las herramientas validadas (`Tool Use`) para cada producto.
- Lanza ramas independientes de forma concurrente con `ThreadPoolExecutor`
  midiendo el tiempo real de reloj frente al tiempo secuencial estimado.
- Dispara `Planificador.replanificar()` si un video falla o tiene
  `commentsDisabled`, saltando al siguiente video candidato.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from typing import Any

from django.conf import settings

from backend.apps.agent.core import (
    PredictorUnavailableError,
    RegistroHerramientas,
    Traza,
    crear_registro_herramientas,
)
from backend.apps.agent.paralelizacion.agregador import (
    agregar_metricas_producto,
    construir_comparativa,
)
from backend.apps.agent.plan_and_execute.estado_plan import EstadoPlan
from backend.apps.agent.plan_and_execute.planificador import Planificador
from backend.apps.reviewiq.youtube_api import filtrar_comentarios_relevantes


class HerramientaFalloError(RuntimeError):
    """Error controlado al ejecutar una herramienta no crítica (permite replanificar)."""

    def __init__(self, error_type: str, mensaje: str) -> None:
        super().__init__(mensaje)
        self.error_type = error_type


class Ejecutor:
    """Ejecuta herramientas en paralelo, replanifica ante fallos y agrega métricas."""

    def __init__(
        self,
        registro: RegistroHerramientas | None = None,
        planificador: Planificador | None = None,
        traza: Traza | None = None,
        max_workers: int = 4,
    ) -> None:
        self.registro = registro or crear_registro_herramientas()
        self.planificador = planificador
        self.traza = traza or Traza()
        self.max_workers = max_workers
        self._replan_lock = Lock()

    def _invocar(self, nombre: str, args: dict[str, Any]) -> dict[str, Any]:
        """Ejecuta una herramienta del registro, anota en Traza y convierte errores."""
        self.traza.accion(nombre, args)
        contenido, es_error, tipo_error = self.registro.ejecutar(nombre, args)
        self.traza.observacion(contenido, es_error=es_error, limite=400)

        if es_error:
            if tipo_error == 'PredictorUnavailableError':
                raise PredictorUnavailableError(contenido)
            raise HerramientaFalloError(tipo_error or 'ToolError', contenido)

        return json.loads(contenido)

    def _replanificar_por_video_fallido(
        self,
        estado: EstadoPlan | None,
        producto: str,
        motivo_error: str,
        siguiente_video: str,
    ) -> None:
        """Invoca `Planificador.replanificar` de forma segura cuando falla un video."""
        if estado is None or self.planificador is None:
            return
        with self._replan_lock:
            disponibles = max(
                1,
                int(getattr(settings, 'REVIEWIQ_AGENT_MAX_STEPS', 6)) - len(estado.hechos()),
            )
            paso_fallido = estado.siguiente()
            if paso_fallido is not None:
                paso_fallido.estado = 'fallido'
                paso_fallido.resultado = f'Fallo en {producto}: {motivo_error}'
            decision = self.planificador.replanificar(estado, disponibles)
            self.traza.nota(
                f'Replanificador ({producto}) -> {decision.accion}:',
                decision.motivo,
                datos={'accion': decision.accion, 'video_alternativo': siguiente_video},
            )
            if decision.accion == 'modificar' and decision.pasos_nuevos:
                estado.reemplazar_pendientes(decision.pasos_nuevos[:disponibles])

    def _investigar_producto(
        self,
        producto: str,
        estado: EstadoPlan | None = None,
    ) -> tuple[dict[str, Any], float]:
        """Ejecuta búsqueda, extracción con replanificación y clasificación ML para un producto."""
        inicio = time.perf_counter()
        max_videos_busqueda = max(1, int(getattr(settings, 'REVIEWIQ_AGENT_MAX_VIDEOS', 3)))
        max_comentarios = max(5, int(getattr(settings, 'REVIEWIQ_AGENT_MAX_COMMENTS', 25)))

        busqueda = self._invocar(
            'buscar_videos_youtube',
            {'consulta': f'{producto} review español', 'max_videos': max_videos_busqueda},
        )
        candidatos = busqueda.get('videos') or []
        if not candidatos:
            raise HerramientaFalloError(
                'SinVideos',
                f"No se encontraron videos en español con comentarios sobre '{producto}'.",
            )

        videos_usados: list[dict[str, Any]] = []
        comentarios_totales: list[dict[str, Any]] = []
        descartados_idioma = 0
        vistos_ids: set[str] = set()

        for idx, video in enumerate(candidatos):
            if len(videos_usados) >= 2 and len(comentarios_totales) >= max_comentarios:
                break
            vid = video['video_id']
            try:
                extraccion = self._invocar(
                    'extraer_comentarios_youtube',
                    {'video_id': vid, 'max_comentarios': max_comentarios},
                )
            except HerramientaFalloError as exc:
                siguiente = candidatos[idx + 1]['video_id'] if idx + 1 < len(candidatos) else 'ninguno'
                self._replanificar_por_video_fallido(estado, producto, str(exc), siguiente)
                continue

            descartados_idioma += int(extraccion.get('descartados_idioma') or 0)
            comentarios_video = extraccion.get('comentarios') or []
            if not comentarios_video:
                siguiente = candidatos[idx + 1]['video_id'] if idx + 1 < len(candidatos) else 'ninguno'
                self._replanificar_por_video_fallido(
                    estado,
                    producto,
                    f'El video {vid} no tuvo comentarios válidos en español.',
                    siguiente,
                )
                continue

            videos_usados.append(video)
            for c in comentarios_video:
                cid = c.get('id') or c.get('text', '')
                if cid not in vistos_ids:
                    vistos_ids.add(cid)
                    comentarios_totales.append(c)

            if len(comentarios_totales) >= max_comentarios:
                break

        if not comentarios_totales:
            raise HerramientaFalloError(
                'SinComentariosValidos',
                f"Los videos encontrados para '{producto}' tenían comentarios cerrados o sin texto en español.",
            )

        comentarios_filtrados, descartados_ruido = filtrar_comentarios_relevantes(
            comentarios_totales,
            producto=producto,
        )
        descartados_llm = 0
        if self.planificador is not None and comentarios_filtrados:
            comentarios_filtrados, descartados_llm = self.planificador.filtrar_comentarios_llm(
                producto,
                comentarios_filtrados,
            )
            descartados_ruido['sobre_video'] += descartados_llm

        if descartados_ruido['sobre_video'] or descartados_ruido['spam_corto']:
            self.traza.nota(
                f'Filtro de relevancia ({producto}):',
                f"conservados={len(comentarios_filtrados)}, "
                f"sobre_video_o_sin_opinion={descartados_ruido['sobre_video']} "
                f"(llm={descartados_llm}), spam_corto={descartados_ruido['spam_corto']}",
                datos={**descartados_ruido, 'llm': descartados_llm},
            )

        lote_textos = [c['text'] for c in comentarios_filtrados[:100]]
        clasificacion = self._invocar(
            'clasificar_comentarios_reviewiq',
            {'textos': lote_textos},
        )
        predicciones = clasificacion.get('predicciones') or []
        metricas = agregar_metricas_producto(
            producto=producto,
            videos_usados=videos_usados,
            comentarios=comentarios_filtrados[:len(predicciones)],
            predicciones=predicciones,
            descartados_idioma=descartados_idioma,
            descartados_ruido=descartados_ruido,
            model_id=clasificacion.get('model_id', ''),
        )
        duracion_ms = round((time.perf_counter() - inicio) * 1000, 2)
        return metricas, duracion_ms

    def ejecutar_productos(
        self,
        productos: list[str],
        estado: EstadoPlan | None = None,
    ) -> dict[str, Any]:
        """Investiga uno o varios productos en paralelo y consolida métricas y tiempos."""
        if not productos:
            raise ValueError('Se requiere al menos un producto para ejecutar.')

        self.traza.seccion(f'Ejecutor en paralelo ({len(productos)} producto/s)')
        inicio_reloj = time.perf_counter()

        resultados_ordenados: list[tuple[dict[str, Any], float] | None] = [None] * len(productos)
        with ThreadPoolExecutor(max_workers=min(len(productos), self.max_workers)) as pool:
            futuros = {
                pool.submit(self._investigar_producto, prod, estado): idx
                for idx, prod in enumerate(productos)
            }
            for futuro, idx in futuros.items():
                resultados_ordenados[idx] = futuro.result()

        tiempo_reloj_ms = round((time.perf_counter() - inicio_reloj) * 1000, 2)
        metricas_lista = [r[0] for r in resultados_ordenados if r is not None]
        suma_secuencial_ms = round(sum(r[1] for r in resultados_ordenados if r is not None), 2)
        ahorro_ms = round(max(0.0, suma_secuencial_ms - tiempo_reloj_ms), 2)

        info_paralelo = {
            'hilos': len(productos),
            'tiempo_reloj_ms': tiempo_reloj_ms,
            'tiempo_secuencial_estimado_ms': suma_secuencial_ms,
            'tiempo_ahorrado_ms': ahorro_ms,
        }
        self.traza.nota(
            'Paralelización:',
            f'{len(productos)} rama(s) en {tiempo_reloj_ms} ms de reloj '
            f'(suma individual: {suma_secuencial_ms} ms, ahorro: {ahorro_ms} ms)',
            datos=info_paralelo,
        )

        # Marcar pasos pendientes como completados con el resumen real obtenido
        if estado is not None:
            resumen_hallazgos = '; '.join(
                f"{m['producto']}: {m['promedio_estrellas']}★ ({m['total_comentarios']} comentarios)"
                for m in metricas_lista
            )
            for paso in estado.pendientes():
                paso.estado = 'completado'
                paso.resultado = resumen_hallazgos

        comparativa = None
        if len(metricas_lista) == 2:
            comparativa = construir_comparativa(metricas_lista[0], metricas_lista[1])

        return {
            'productos': metricas_lista,
            'comparativa': comparativa,
            'paralelizacion': info_paralelo,
        }
