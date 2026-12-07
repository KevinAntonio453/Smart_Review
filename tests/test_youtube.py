"""Pruebas unitarias para el módulo de YouTube (API v3, filtro de idioma y lote ML)."""

import os
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
os.environ.setdefault('USE_SQLITE', '1')

import django
django.setup()

import uuid
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from backend.apps.reviewiq.models import ComentarioCrudo, Entidad
from backend.apps.reviewiq.youtube_api import (
    YouTubeCommentsDisabledError,
    YouTubeQuotaExceededError,
    buscar_videos_youtube_api,
    es_comentario_espanol,
    filtrar_comentarios_espanol,
    limpiar_cache_youtube,
    obtener_comentarios_youtube_api,
)
from backend.apps.reviewiq.youtube_scraper import (
    extraer_comentarios_youtube,
    extraer_comentarios_youtube_detalle,
    extraer_video_id,
    sincronizar_app_youtube,
)


def _mock_response(status_code: int = 200, payload: dict | None = None) -> MagicMock:
    resp = MagicMock()
    resp.status_code = status_code
    resp.ok = 200 <= status_code < 300
    resp.json.return_value = payload or {}
    resp.text = str(payload or '')
    return resp


class YouTubeExtractorTests(TestCase):
    def setUp(self):
        limpiar_cache_youtube()

    def test_extraer_video_id(self):
        self.assertEqual(extraer_video_id('https://www.youtube.com/watch?v=dQw4w9WgXcQ'), 'dQw4w9WgXcQ')
        self.assertEqual(extraer_video_id('https://youtu.be/dQw4w9WgXcQ'), 'dQw4w9WgXcQ')
        self.assertEqual(extraer_video_id('https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s&feature=shared'), 'dQw4w9WgXcQ')
        self.assertEqual(extraer_video_id('https://www.youtube.com/shorts/dQw4w9WgXcQ'), 'dQw4w9WgXcQ')
        self.assertEqual(extraer_video_id('dQw4w9WgXcQ'), 'dQw4w9WgXcQ')
        self.assertEqual(extraer_video_id('https://otra-cosa.com/pagina'), '')

    def test_filtro_idioma_espanol(self):
        self.assertTrue(es_comentario_espanol('Excelente impresora 3D, la calidad de las piezas es brutal.'))
        self.assertTrue(es_comentario_espanol('Muy bueno!'))
        self.assertTrue(es_comentario_espanol('La app funciona bien pero el soporte es lento.'))
        self.assertFalse(es_comentario_espanol('Great printer, amazing quality and very fast shipping!'))
        self.assertFalse(es_comentario_espanol('Muito bom produto, chegou rapido e recomendo!'))
        self.assertFalse(es_comentario_espanol('Não gostei dessa impressora, péssima qualidade.'))
        self.assertFalse(es_comentario_espanol('123456 !!!'))

        comentarios = [
            {'id': '1', 'author': 'Ana', 'text': 'Excelente calidad y muy silenciosa al imprimir.'},
            {'id': '2', 'author': 'John', 'text': 'This printer is awesome for beginners.'},
            {'id': '3', 'author': 'Joao', 'text': 'Muito bom, obrigado pelo video!'},
            {'id': '4', 'author': 'Luis', 'text': 'Pésima experiencia, se tapó la boquilla al segundo día.'},
        ]
        validos, descartados = filtrar_comentarios_espanol(comentarios)
        self.assertEqual([c['id'] for c in validos], ['1', '4'])
        self.assertEqual(descartados, 2)

    @override_settings(YOUTUBE_API_KEY='fake-yt-key')
    @patch('backend.apps.reviewiq.youtube_api.requests.get')
    def test_buscar_videos_youtube_api_y_cache(self, mock_get):
        search_payload = {
            'items': [
                {'id': {'videoId': 'vid11111111'}, 'snippet': {'title': 'Review &quot;Bambu Lab A1&quot;'}},
                {'id': {'videoId': 'vid22222222'}, 'snippet': {'title': 'Video sin comentarios'}},
                {'id': {'videoId': 'vid33333333'}, 'snippet': {'title': 'Comparativa 3D'}},
            ]
        }
        videos_payload = {
            'items': [
                {
                    'id': 'vid11111111',
                    'snippet': {
                        'title': 'Review &quot;Bambu Lab A1&quot;',
                        'channelTitle': 'MakerES',
                        'publishedAt': '2026-01-10T10:00:00Z',
                        'defaultAudioLanguage': 'es',
                        'thumbnails': {'high': {'url': 'https://img.example/1.jpg'}},
                    },
                    'statistics': {'commentCount': '48', 'viewCount': '12000'},
                },
                {
                    'id': 'vid22222222',
                    'snippet': {'title': 'Video sin comentarios', 'channelTitle': 'Otro'},
                    'statistics': {'commentCount': '0', 'viewCount': '100'},
                },
                {
                    'id': 'vid33333333',
                    'snippet': {'title': 'Comparativa 3D', 'channelTitle': 'Impresion3D'},
                    'statistics': {'commentCount': '15', 'viewCount': '3000'},
                },
            ]
        }
        mock_get.side_effect = [_mock_response(200, search_payload), _mock_response(200, videos_payload)]

        resultados = buscar_videos_youtube_api('Bambu Lab A1', max_results=2, lang='es')
        self.assertEqual(len(resultados), 2)
        self.assertEqual(resultados[0]['video_id'], 'vid11111111')
        self.assertEqual(resultados[0]['title'], 'Review "Bambu Lab A1"')
        self.assertEqual(resultados[0]['comment_count'], 48)
        self.assertEqual(resultados[1]['video_id'], 'vid33333333')

        # Verificar que search.list usó relevanceLanguage=es sin regionCode
        llamada_search = mock_get.call_args_list[0].kwargs['params']
        self.assertEqual(llamada_search['relevanceLanguage'], 'es')
        self.assertNotIn('regionCode', llamada_search)

        # Segunda llamada idéntica debe salir de caché (sin incrementar mock_get.call_count)
        resultados_cache = buscar_videos_youtube_api('Bambu Lab A1', max_results=2, lang='es')
        self.assertEqual(len(resultados_cache), 2)
        self.assertEqual(mock_get.call_count, 2)

    @override_settings(YOUTUBE_API_KEY='fake-yt-key')
    @patch('backend.apps.reviewiq.youtube_api.requests.get')
    def test_obtener_comentarios_api_errores(self, mock_get):
        mock_get.return_value = _mock_response(
            403,
            {'error': {'message': 'Disabled', 'errors': [{'reason': 'commentsDisabled'}]}},
        )
        with self.assertRaises(YouTubeCommentsDisabledError):
            obtener_comentarios_youtube_api('vidDisabled01', cantidad=10)

        mock_get.return_value = _mock_response(
            403,
            {'error': {'message': 'Quota', 'errors': [{'reason': 'quotaExceeded'}]}},
        )
        with self.assertRaises(YouTubeQuotaExceededError):
            obtener_comentarios_youtube_api('vidQuota00001', cantidad=10, use_cache=False)

    @override_settings(YOUTUBE_API_KEY='fake-yt-key')
    @patch('backend.apps.reviewiq.youtube_scraper.obtener_comentarios_youtube_api')
    def test_extraer_comentarios_propaga_disabled_y_filtra_espanol(self, mock_api_comments):
        mock_api_comments.side_effect = YouTubeCommentsDisabledError('Comentarios deshabilitados')
        with self.assertRaises(YouTubeCommentsDisabledError):
            extraer_comentarios_youtube('https://www.youtube.com/watch?v=dQw4w9WgXcQ', cantidad=5)

        mock_api_comments.side_effect = None
        mock_api_comments.return_value = [
            {'id': 'c1', 'author': 'Marta', 'text': 'Muy buena calidad de impresión en PLA.', 'time': '', 'likes': 4},
            {'id': 'c2', 'author': 'Bob', 'text': 'Best printer I have bought this year.', 'time': '', 'likes': 2},
            {'id': 'c3', 'author': 'Diego', 'text': 'No recomiendo este modelo, falla mucho el extrusor.', 'time': '', 'likes': 1},
        ]
        detalle = extraer_comentarios_youtube_detalle('dQw4w9WgXcQ', cantidad=5)
        self.assertEqual(detalle['fuente_extraccion'], 'youtube_api_v3')
        self.assertEqual(detalle['total_crudos'], 3)
        self.assertEqual(detalle['descartados_idioma'], 1)
        self.assertEqual(len(detalle['comentarios']), 2)

    @override_settings(YOUTUBE_API_KEY='fake-yt-key')
    @patch('backend.apps.reviewiq.youtube_scraper.obtener_comentarios_youtube_api')
    def test_sincronizar_app_youtube_en_lote(self, mock_api_comments):
        mock_api_comments.return_value = [
            {'id': 'yt1', 'author': 'Carlos', 'text': 'Excelente impresora, súper rápida y precisa.', 'time': '', 'likes': 10},
            {'id': 'yt2', 'author': 'Elena', 'text': 'Pésimo soporte técnico y piezas con defectos.', 'time': '', 'likes': 7},
            {'id': 'yt3', 'author': 'Mike', 'text': 'Works well with PETG filament, very happy.', 'time': '', 'likes': 3},
            {'id': 'yt4', 'author': 'Sofia', 'text': 'Funciona bien pero el precio del repuesto es caro.', 'time': '', 'likes': 2},
        ]
        entidad = Entidad.objects.create(
            nombre='Bambu Lab A1 Test',
            categoria='delivery',
            tipo_fuente='youtube',
            identificador_externo=f'test_yt_{uuid.uuid4().hex[:8]}',
        )

        resultado = sincronizar_app_youtube(
            package_id_o_entidad_id=str(entidad.id),
            video_url='https://www.youtube.com/watch?v=dQw4w9WgXcQ',
            cantidad=10,
        )

        self.assertEqual(resultado['status'], 'success')
        self.assertEqual(resultado['fuente_extraccion'], 'youtube_api_v3')
        self.assertEqual(resultado['descartados_idioma'], 1)
        self.assertEqual(resultado['nuevos_comentarios'], 3)
        self.assertEqual(resultado['total_procesadas'], 3)
        self.assertIn('semaforo', resultado)

        comentarios = ComentarioCrudo.objects.filter(entidad=entidad)
        self.assertEqual(comentarios.count(), 3)
        for c in comentarios:
            self.assertEqual(c.fuente, 'youtube')
            self.assertIsNone(c.estrellas_origen)
            self.assertIsNotNone(c.diagnostico)
            self.assertGreaterEqual(c.diagnostico.estrellas_predichas, 1)
            self.assertLessEqual(c.diagnostico.estrellas_predichas, 5)

    @patch('backend.apps.reviewiq.views.buscar_videos_youtube_api')
    def test_endpoint_search_youtube(self, mock_buscar):
        mock_buscar.return_value = [
            {
                'video_id': 'abc12345678',
                'url': 'https://www.youtube.com/watch?v=abc12345678',
                'title': 'Review Bambu Lab A1 en español',
                'channel': 'Maker3D',
                'published_at': '2026-02-01T00:00:00Z',
                'thumbnail': 'https://img.youtube.com/vi/abc12345678/hqdefault.jpg',
                'comment_count': 34,
                'view_count': 5400,
                'default_language': 'es',
            }
        ]
        client = APIClient()

        bad_resp = client.get('/api/v1/reputation/search/youtube/')
        self.assertEqual(bad_resp.status_code, 400)

        ok_resp = client.get('/api/v1/reputation/search/youtube/?q=Bambu+Lab+A1&n=3')
        self.assertEqual(ok_resp.status_code, 200)
        data = ok_resp.json()
        self.assertEqual(data['status'], 'success')
        self.assertEqual(data['lang'], 'es')
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['results'][0]['video_id'], 'abc12345678')


if __name__ == '__main__':
    unittest.main()
