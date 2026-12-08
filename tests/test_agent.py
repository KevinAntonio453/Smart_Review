"""Pruebas unitarias e integración con mocks para el Agente ReviewIQ (Fase 2)."""

from __future__ import annotations

import json
import os
from typing import Any
from unittest.mock import patch

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
os.environ.setdefault('USE_SQLITE', '1')

import django
django.setup()

from django.test import TestCase
from rest_framework.test import APIClient

from backend.apps.agent.core import (
    PredictorUnavailableError,
    RespuestaLLM,
    Uso,
    crear_registro_herramientas,
)
from backend.apps.agent.orchestrator import AgenteReviewIQ
from backend.apps.agent.plan_and_execute.estado_plan import (
    AnalisisSolicitud,
    DecisionReplan,
    FiltroComentariosRelevantes,
    PlanPropuesto,
)
from backend.apps.reviewiq.youtube_api import (
    YouTubeCommentsDisabledError,
    filtrar_comentarios_relevantes,
)


class FakeClienteLLM:
    """ClienteLLM simulado para probar Plan-and-Execute sin consumir cuota de Gemini."""

    def __init__(
        self,
        analisis: AnalisisSolicitud | None = None,
        plan: list[str] | None = None,
        replan: DecisionReplan | None = None,
        respuesta_final: str = 'Resumen verificado de opiniones en YouTube.',
    ) -> None:
        self.modelo = 'gemini-2.5-flash'
        self.modelo_rapido = 'gemini-2.5-flash'
        self.esfuerzo = 'medium'
        self.uso = Uso(llamadas=0, tokens_entrada=0, tokens_salida=0)
        self._analisis = analisis or AnalisisSolicitud(
            tipo='investigacion_simple',
            productos=['Bambu Lab A1'],
            mensaje_usuario='',
        )
        self._plan = plan or [
            'Buscar videos en español sobre el producto',
            'Extraer y filtrar comentarios en español',
            'Clasificar estrellas con ReviewIQ',
        ]
        self._replan = replan or DecisionReplan(
            accion='modificar',
            motivo='El primer video tenía comentarios cerrados; se continúa con el siguiente candidato.',
            pasos_nuevos=['Probar siguiente video candidato', 'Clasificar estrellas con ReviewIQ'],
        )
        self._respuesta_final = respuesta_final

    def estructurado(self, esquema: type, mensaje: str, **kwargs: Any) -> Any:
        self.uso.llamadas += 1
        self.uso.tokens_entrada += 120
        self.uso.tokens_salida += 40
        if esquema is AnalisisSolicitud:
            return self._analisis
        if esquema is PlanPropuesto:
            return PlanPropuesto(pasos=self._plan)
        if esquema is DecisionReplan:
            return self._replan
        if esquema is FiltroComentariosRelevantes:
            return FiltroComentariosRelevantes(indices_validos=list(range(100)))
        raise ValueError(f'Esquema no soportado en FakeClienteLLM: {esquema}')

    def completar(self, mensaje: str, **kwargs: Any) -> RespuestaLLM:
        self.uso.llamadas += 1
        self.uso.tokens_entrada += 200
        self.uso.tokens_salida += 80
        return RespuestaLLM(texto=self._respuesta_final)


class AgentCoreTests(TestCase):
    def test_registro_herramientas_contrato_y_validacion(self):
        registro = crear_registro_herramientas()
        esquemas = registro.a_api()
        nombres = [e['name'] for e in esquemas]
        self.assertEqual(
            nombres,
            [
                'buscar_videos_youtube',
                'extraer_comentarios_youtube',
                'clasificar_comentarios_reviewiq',
            ],
        )

        # Argumento fuera de rango (max_videos=99 > 3) debe fallar por validación Pydantic
        contenido, es_error, tipo_err = registro.ejecutar(
            'buscar_videos_youtube',
            {'consulta': 'Bambu Lab A1', 'max_videos': 99},
        )
        self.assertTrue(es_error)
        self.assertEqual(tipo_err, 'ValidationError')
        self.assertIn('max_videos', contenido)

        # Si el servicio ML falla, se propaga PredictorUnavailableError
        with patch(
            'backend.apps.agent.core.tools.predecir_por_lote',
            side_effect=RuntimeError('Modelo no cargado'),
        ):
            contenido_ml, es_error_ml, tipo_ml = registro.ejecutar(
                'clasificar_comentarios_reviewiq',
                {'textos': ['Excelente impresora 3D']},
            )
        self.assertTrue(es_error_ml)
        self.assertEqual(tipo_ml, 'PredictorUnavailableError')
        self.assertIn('Modelo no cargado', contenido_ml)

    def test_rutas_controladas_incompleta_y_fuera_de_alcance(self):
        cliente_incompleta = FakeClienteLLM(
            analisis=AnalisisSolicitud(
                tipo='incompleta',
                productos=[],
                mensaje_usuario='Por favor indica qué segundo producto quieres comparar.',
            )
        )
        with patch('backend.apps.agent.core.tools.buscar_videos_youtube_api') as mock_yt:
            res = AgenteReviewIQ(cliente=cliente_incompleta).resolver('Quiero comparar la Creality K1')
            mock_yt.assert_not_called()
        self.assertEqual(res['status'], 'needs_input')
        self.assertEqual(res['tipo_flujo'], 'incompleta')
        self.assertEqual(res['metricas_productos'], [])

        cliente_fuera = FakeClienteLLM(
            analisis=AnalisisSolicitud(
                tipo='fuera_de_alcance',
                productos=[],
                mensaje_usuario='Solo analizo opiniones de productos en YouTube dentro de ReviewIQ.',
            )
        )
        res_fuera = AgenteReviewIQ(cliente=cliente_fuera).resolver('Dame una receta de pasta')
        self.assertEqual(res_fuera['status'], 'out_of_scope')
        self.assertEqual(res_fuera['tipo_flujo'], 'fuera_de_alcance')

    @patch('backend.apps.agent.core.tools.predecir_por_lote')
    @patch('backend.apps.agent.core.tools.extraer_comentarios_youtube_detalle')
    @patch('backend.apps.agent.core.tools.buscar_videos_youtube_api')
    def test_investigacion_simple_replanifica_en_video_cerrado_y_agrega_metricas(
        self,
        mock_buscar,
        mock_extraer,
        mock_predecir,
    ):
        mock_buscar.return_value = [
            {
                'video_id': 'vid_cerrado',
                'title': 'Review cerrado',
                'channel': 'Canal 1',
                'url': 'https://youtube.com/watch?v=vid_cerrado',
                'thumbnail': '',
                'comment_count': 10,
            },
            {
                'video_id': 'vid_valido1',
                'title': 'Review Bambu Lab A1',
                'channel': 'MakerES',
                'url': 'https://youtube.com/watch?v=vid_valido1',
                'thumbnail': '',
                'comment_count': 30,
            },
        ]

        def extraer_side_effect(video_id: str, **kwargs: Any) -> dict[str, Any]:
            if video_id == 'vid_cerrado':
                raise YouTubeCommentsDisabledError('Comentarios deshabilitados en vid_cerrado')
            return {
                'video_id': video_id,
                'fuente_extraccion': 'youtube_api_v3',
                'total_crudos': 5,
                'descartados_idioma': 3,
                'comentarios': [
                    {'id': 'c1', 'author': 'Ana', 'text': 'Excelente impresora, muy rápida.', 'likes': 12},
                    {'id': 'c2', 'author': 'Luis', 'text': 'Buena calidad pero algo ruidosa.', 'likes': 4},
                ],
            }

        mock_extraer.side_effect = extraer_side_effect
        mock_predecir.return_value = {
            'predictions': [
                {'stars': 5, 'probabilities': {'5': 0.91, '4': 0.09}, 'model_id': 'reviewiq-quick-test'},
                {'stars': 3, 'probabilities': {'3': 0.72, '4': 0.28}, 'model_id': 'reviewiq-quick-test'},
            ],
            'count': 2,
            'total_inference_ms': 3.5,
        }

        agente = AgenteReviewIQ(cliente=FakeClienteLLM())
        res = agente.resolver('¿Qué opina la gente de Bambu Lab A1?')

        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['tipo_flujo'], 'investigacion_simple')
        self.assertGreaterEqual(res['replanificaciones'], 1)
        self.assertEqual(len(res['metricas_productos']), 1)

        m = res['metricas_productos'][0]
        self.assertEqual(m['producto'], 'Bambu Lab A1')
        self.assertEqual(m['total_comentarios'], 2)
        self.assertEqual(m['descartados_idioma'], 3)
        self.assertEqual(m['promedio_estrellas'], 4.12)
        self.assertEqual(m['mediana_estrellas'], 4.0)
        self.assertEqual(m['distribucion_estrellas']['5'], 1)
        self.assertEqual(m['distribucion_estrellas']['3'], 1)
        self.assertEqual(m['videos_usados'][0]['video_id'], 'vid_valido1')
        self.assertIsNone(res['comparativa'])
        self.assertGreater(len(res['traza']), 0)

    @patch('backend.apps.agent.core.tools.predecir_por_lote')
    @patch('backend.apps.agent.core.tools.extraer_comentarios_youtube_detalle')
    @patch('backend.apps.agent.core.tools.buscar_videos_youtube_api')
    def test_comparativa_paralela_dos_productos(
        self,
        mock_buscar,
        mock_extraer,
        mock_predecir,
    ):
        def buscar_side_effect(query: str, max_results: int = 3, **kwargs: Any) -> list[dict[str, Any]]:
            if 'Bambu' in query:
                return [{'video_id': 'vid_bambu001', 'title': 'Bambu review', 'channel': 'C1', 'url': 'u1', 'thumbnail': '', 'comment_count': 20}]
            return [{'video_id': 'vid_creality', 'title': 'Creality review', 'channel': 'C2', 'url': 'u2', 'thumbnail': '', 'comment_count': 20}]

        def extraer_side_effect(video_id: str, **kwargs: Any) -> dict[str, Any]:
            if video_id == 'vid_bambu001':
                return {
                    'video_id': video_id,
                    'fuente_extraccion': 'youtube_api_v3',
                    'total_crudos': 2,
                    'descartados_idioma': 1,
                    'comentarios': [{'id': 'b1', 'author': 'A', 'text': 'Increíble precisión en cada pieza.'}],
                }
            return {
                'video_id': video_id,
                'fuente_extraccion': 'youtube_api_v3',
                'total_crudos': 3,
                'descartados_idioma': 2,
                'comentarios': [{'id': 'k1', 'author': 'B', 'text': 'Tuve problemas con la cama caliente.'}],
            }

        def predecir_side_effect(textos: list[str]) -> dict[str, Any]:
            if 'Increíble' in textos[0]:
                return {
                    'predictions': [{'stars': 5, 'probabilities': {'5': 0.95}, 'model_id': 'reviewiq-quick-test'}],
                    'count': 1,
                    'total_inference_ms': 2.1,
                }
            return {
                'predictions': [{'stars': 2, 'probabilities': {'2': 0.88}, 'model_id': 'reviewiq-quick-test'}],
                'count': 1,
                'total_inference_ms': 2.0,
            }

        mock_buscar.side_effect = buscar_side_effect
        mock_extraer.side_effect = extraer_side_effect
        mock_predecir.side_effect = predecir_side_effect

        cliente = FakeClienteLLM(
            analisis=AnalisisSolicitud(
                tipo='comparativa',
                productos=['Bambu Lab A1', 'Creality K1'],
                mensaje_usuario='',
            )
        )
        res = AgenteReviewIQ(cliente=cliente).resolver('Compara Bambu Lab A1 vs Creality K1')

        self.assertEqual(res['status'], 'success')
        self.assertEqual(res['tipo_flujo'], 'comparativa')
        self.assertEqual(res['paralelizacion']['hilos'], 2)
        self.assertEqual(res['comparativa']['ganador_estrellas'], 'Bambu Lab A1')
        self.assertEqual(res['comparativa']['diferencia_estrellas'], 3.0)

    @patch('backend.apps.agent.core.tools.predecir_por_lote', side_effect=RuntimeError('Modelo caído'))
    @patch('backend.apps.agent.core.tools.extraer_comentarios_youtube_detalle')
    @patch('backend.apps.agent.core.tools.buscar_videos_youtube_api')
    def test_predictor_no_disponible_aborta_sin_inventar(
        self,
        mock_buscar,
        mock_extraer,
        mock_predecir,
    ):
        mock_buscar.return_value = [
            {'video_id': 'vid_ok_0001', 'title': 'Video', 'channel': 'C', 'url': 'u', 'thumbnail': '', 'comment_count': 10}
        ]
        mock_extraer.return_value = {
            'video_id': 'vid_ok_0001',
            'fuente_extraccion': 'youtube_api_v3',
            'total_crudos': 1,
            'descartados_idioma': 0,
            'comentarios': [{'id': 'x1', 'author': 'Ana', 'text': 'Muy buen producto.'}],
        }

        res = AgenteReviewIQ(cliente=FakeClienteLLM()).resolver('Analiza Bambu Lab A1')
        self.assertEqual(res['status'], 'prediction_service_error')
        self.assertEqual(res['metricas_productos'], [])

    def test_filtro_relevancia_por_puntaje(self):
        comentarios = [
            {'id': '1', 'text': 'Buen video, saludos desde Colombia'},
            {'id': '2', 'text': 'El video muestra que la impresora es excelente'},
            {'id': '3', 'text': 'ok'},
            {'id': '4', 'text': 'Me llegó ayer por la tarde en su caja'},
        ]
        validos, desglose = filtrar_comentarios_relevantes(comentarios, producto='Bambu Lab A1')
        self.assertEqual([c['id'] for c in validos], ['2', '4'])
        self.assertEqual(validos[0]['relevancia'], 1.0)
        self.assertEqual(validos[1]['relevancia'], 0.6)
        self.assertEqual(desglose, {'sobre_video': 1, 'spam_corto': 1})


class AgentEndpointTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_endpoint_validacion_y_estados(self):
        # 400 si falta consulta o es muy corta
        resp_bad = self.client.post('/api/v1/agent/query/', {'consulta': 'a'}, format='json')
        self.assertEqual(resp_bad.status_code, 400)

        # 200 en éxito simulado
        payload_ok = {
            'status': 'success',
            'tipo_flujo': 'investigacion_simple',
            'respuesta': 'Resultado verificado.',
            'plan': [],
            'replanificaciones': 0,
            'metricas_productos': [],
            'comparativa': None,
            'paralelizacion': None,
            'uso_llm': {'llamadas': 2, 'tokens_entrada': 100, 'tokens_salida': 50, 'tokens_totales': 150},
            'traza': [],
        }
        with patch('backend.apps.agent.views.AgenteReviewIQ.resolver', return_value=payload_ok):
            resp_ok = self.client.post(
                '/api/v1/agent/query/',
                {'consulta': '¿Qué opina la gente de Bambu Lab A1?'},
                format='json',
            )
        self.assertEqual(resp_ok.status_code, 200)
        self.assertEqual(resp_ok.json()['status'], 'success')

        # 503 si el predictor ML no está disponible
        with patch(
            'backend.apps.agent.views.AgenteReviewIQ.resolver',
            return_value={**payload_ok, 'status': 'prediction_service_error'},
        ):
            resp_503 = self.client.post(
                '/api/v1/agent/query/',
                {'consulta': 'Analiza Bambu Lab A1'},
                format='json',
            )
        self.assertEqual(resp_503.status_code, 503)

        # 502 si falla YouTube o el LLM
        with patch(
            'backend.apps.agent.views.AgenteReviewIQ.resolver',
            return_value={**payload_ok, 'status': 'youtube_error'},
        ):
            resp_502 = self.client.post(
                '/api/v1/agent/query/',
                {'consulta': 'Analiza Bambu Lab A1'},
                format='json',
            )
        self.assertEqual(resp_502.status_code, 502)
