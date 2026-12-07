"""Extractor de comentarios de YouTube e integración con el motor de IA de ReviewIQ."""

from __future__ import annotations

import json
import logging
import re
import urllib.request
from itertools import islice
from typing import Any

from django.conf import settings

from backend.api.service import model_service
from backend.apps.reviewiq.dimensions import calcular_semaforo_entidad, puntuar_dimensiones
from backend.apps.reviewiq.models import ComentarioCrudo, DiagnosticoIQ, Entidad
from backend.apps.reviewiq.youtube_api import (
    YouTubeAPIError,
    YouTubeCommentsDisabledError,
    YouTubeVideoNotFoundError,
    filtrar_comentarios_espanol,
    obtener_comentarios_youtube_api,
)

logger = logging.getLogger('reviewiq.youtube_scraper')

# Expresión regular para capturar el ID de video de YouTube
YOUTUBE_URL_PATTERNS = [
    r'(?:v=|\/)([0-9A-Za-z_-]{11}).*',
    r'(?:embed\/|v\/|shorts\/)([0-9A-Za-z_-]{11})',
    r'youtu\.be\/([0-9A-Za-z_-]{11})',
]

_DEMO_COMMENTS = [
    {"author": "Carlos_Bolivia", "text": "La aplicación es muy buena pero a veces el delivery tarda bastante en llegar a mi zona.", "likes": 12},
    {"author": "Mariana_LP", "text": "Excelente servicio, la comida llegó caliente y el repartidor fue muy amable.", "likes": 25},
    {"author": "TechReview_BO", "text": "Pésima atención al cliente, tuve un reclamo por un cobro duplicado y nunca me respondieron.", "likes": 40},
    {"author": "JuanPerez23", "text": "La última actualización tiene un bug horrible, la app se traba y se cierra sola.", "likes": 8},
    {"author": "Gaby_Santacruz", "text": "Me encanta, los precios son muy económicos y siempre tienen buenas promociones.", "likes": 15},
    {"author": "Andres_V", "text": "El pedido llegó a tiempo y todo muy rico, totalmente recomendado.", "likes": 5},
    {"author": "Rodrigo_Cbb", "text": "Muy caro el envío comparado con otras apps, no vale la pena.", "likes": 19},
    {"author": "Sofi_T", "text": "Soporte no ayuda para nada, pésimo trato del personal cuando llamé.", "likes": 31},
]


def extraer_video_id(url_o_id: str) -> str:
    """Extrae el ID único de 11 caracteres de un enlace de YouTube."""
    if not url_o_id:
        return ''
    url_o_id = url_o_id.strip()
    if re.fullmatch(r'[0-9A-Za-z_-]{11}', url_o_id):
        return url_o_id

    for pattern in YOUTUBE_URL_PATTERNS:
        match = re.search(pattern, url_o_id)
        if match:
            return match.group(1)
    return ''


def _extraer_via_downloader(video_id: str, cantidad: int) -> list[dict[str, Any]]:
    from youtube_comment_downloader import SORT_BY_RECENT, YoutubeCommentDownloader

    downloader = YoutubeCommentDownloader()
    video_url = f'https://www.youtube.com/watch?v={video_id}'
    raw_comments = downloader.get_comments_from_url(video_url, sort_by=SORT_BY_RECENT)
    comentarios: list[dict[str, Any]] = []
    for item in islice(raw_comments, cantidad):
        texto = (item.get('text') or '').strip()
        if texto:
            comentarios.append({
                'id': str(item.get('cid') or item.get('id') or f'yt_{video_id}_{len(comentarios)}'),
                'author': item.get('author') or 'Usuario de YouTube',
                'text': texto,
                'time': item.get('time') or '',
                'likes': int(item.get('votes') or item.get('likes') or 0),
            })
    return comentarios


def _extraer_via_innertube(video_id: str, cantidad: int) -> list[dict[str, Any]]:
    url = f'https://www.youtube.com/watch?v={video_id}'
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept-Language': 'es-419,es;q=0.9',
    }
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=10) as resp:
        html_body = resp.read().decode('utf-8', errors='ignore')

    api_match = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html_body)
    token_match = re.search(r'"continuationCommand":\{"token":"([^"]+)"', html_body)
    if not (api_match and token_match):
        return []

    post_url = f'https://www.youtube.com/youtubei/v1/next?key={api_match.group(1)}'
    payload = {
        'context': {
            'client': {
                'clientName': 'WEB',
                'clientVersion': '2.20240101.01.00',
                'hl': 'es',
                'gl': 'BO',
            }
        },
        'continuation': token_match.group(1),
    }
    post_req = urllib.request.Request(
        post_url,
        data=json.dumps(payload).encode('utf-8'),
        headers={'Content-Type': 'application/json', 'User-Agent': headers['User-Agent']},
    )
    comentarios: list[dict[str, Any]] = []
    with urllib.request.urlopen(post_req, timeout=10) as api_resp:
        data = json.loads(api_resp.read().decode('utf-8', errors='ignore'))

    for ep in data.get('onResponseReceivedEndpoints', []):
        items = ep.get('appendContinuationItemsAction', {}).get('continuationItems', [])
        for ci in items:
            cmt = ci.get('commentThreadRenderer', {}).get('comment', {}).get('commentRenderer', {})
            if not cmt:
                continue
            author = cmt.get('authorText', {}).get('simpleText', 'Usuario YouTube')
            runs = cmt.get('contentText', {}).get('runs', [])
            text = ''.join(r.get('text', '') for r in runs).strip()
            cid = cmt.get('commentId', '')
            if text:
                comentarios.append({
                    'id': cid or f'yt_{video_id}_{len(comentarios)}',
                    'author': author,
                    'text': text,
                    'time': '',
                    'likes': 0,
                })
                if len(comentarios) >= cantidad:
                    return comentarios
    return comentarios


def extraer_comentarios_youtube_detalle(
    video_url_o_id: str,
    cantidad: int = 30,
    *,
    filtrar_espanol: bool = True,
    allow_demo_fallback: bool = False,
) -> dict[str, Any]:
    """Descarga comentarios públicos de YouTube priorizando API v3 y filtrando español.

    Lanza `YouTubeCommentsDisabledError`, `YouTubeVideoNotFoundError` o
    `YouTubeAPIError` cuando el video no tiene comentarios disponibles y no se
    habilita `allow_demo_fallback`.
    """
    video_id = extraer_video_id(video_url_o_id)
    if not video_id:
        raise ValueError(f"No se pudo identificar un ID de video de YouTube válido en '{video_url_o_id}'.")

    bounded = max(1, min(int(cantidad), 100))
    fetch_target = min(bounded * 2, 100) if filtrar_espanol else bounded

    comentarios_crudos: list[dict[str, Any]] = []
    fuente_extraccion = ''
    errores: list[str] = []

    # 1. Prioridad: YouTube Data API v3 cuando existe YOUTUBE_API_KEY
    if getattr(settings, 'YOUTUBE_API_KEY', '').strip():
        try:
            comentarios_crudos = obtener_comentarios_youtube_api(video_id, cantidad=fetch_target)
            fuente_extraccion = 'youtube_api_v3'
        except (YouTubeCommentsDisabledError, YouTubeVideoNotFoundError):
            raise
        except YouTubeAPIError as exc:
            errores.append(str(exc))
            logger.warning('YouTube API v3 falló para %s, intentando respaldo: %s', video_id, exc)

    # 2. Respaldo: youtube-comment-downloader
    if not comentarios_crudos:
        try:
            comentarios_crudos = _extraer_via_downloader(video_id, fetch_target)
            if comentarios_crudos:
                fuente_extraccion = 'youtube_comment_downloader'
        except Exception as exc:
            errores.append(f'downloader: {exc}')
            logger.warning('No se pudo usar youtube-comment-downloader para %s: %s', video_id, exc)

    # 3. Respaldo HTTP: Innertube
    if not comentarios_crudos:
        try:
            comentarios_crudos = _extraer_via_innertube(video_id, fetch_target)
            if comentarios_crudos:
                fuente_extraccion = 'innertube'
        except Exception as exc:
            errores.append(f'innertube: {exc}')
            logger.warning('Extracción directa vía Innertube falló para %s: %s', video_id, exc)

    # 4. Respaldo de demostración solo si el llamador lo permite explícitamente
    if not comentarios_crudos and allow_demo_fallback:
        logger.info('Usando catálogo de respaldo de comentarios de YouTube para %s.', video_id)
        comentarios_crudos = [
            {
                'id': f'yt_demo_{video_id}_{idx}',
                'author': m['author'],
                'text': m['text'],
                'time': 'hace 1 día',
                'likes': m['likes'],
            }
            for idx, m in enumerate(_DEMO_COMMENTS[:bounded])
        ]
        fuente_extraccion = 'demo'

    if not comentarios_crudos:
        detalle_err = '; '.join(errores) if errores else 'el video no tiene comentarios públicos disponibles'
        raise YouTubeAPIError(f'No se pudieron extraer comentarios del video {video_id}: {detalle_err}')

    total_crudos = len(comentarios_crudos)
    descartados_idioma = 0
    if filtrar_espanol:
        comentarios_filtrados, descartados_idioma = filtrar_comentarios_espanol(comentarios_crudos)
    else:
        comentarios_filtrados = comentarios_crudos

    comentarios_finales = comentarios_filtrados[:bounded]
    return {
        'video_id': video_id,
        'comentarios': comentarios_finales,
        'fuente_extraccion': fuente_extraccion,
        'total_crudos': total_crudos,
        'descartados_idioma': descartados_idioma,
    }


def extraer_comentarios_youtube(
    video_url_o_id: str,
    cantidad: int = 30,
    *,
    filtrar_espanol: bool = True,
    allow_demo_fallback: bool = False,
) -> list[dict[str, Any]]:
    """Descarga comentarios públicos de un video de YouTube como lista de diccionarios."""
    detalle = extraer_comentarios_youtube_detalle(
        video_url_o_id,
        cantidad=cantidad,
        filtrar_espanol=filtrar_espanol,
        allow_demo_fallback=allow_demo_fallback,
    )
    return detalle['comentarios']


def sincronizar_app_youtube(
    package_id_o_entidad_id: str,
    video_url: str,
    cantidad: int = 30,
    nombre_app: str = None,
    categoria: str = 'delivery',
) -> dict[str, Any]:
    """Descarga comentarios de YouTube, los clasifica en lote con ReviewIQ y guarda el Semáforo."""
    video_id = extraer_video_id(video_url)
    if not video_id:
        raise ValueError(f"URL de YouTube inválida: '{video_url}'.")

    # 1. Obtener o crear la Entidad
    entidad = None
    try:
        import uuid
        uid = uuid.UUID(str(package_id_o_entidad_id))
        entidad = Entidad.objects.filter(id=uid).first()
    except (ValueError, TypeError):
        pass

    if not entidad:
        entidad = Entidad.objects.filter(identificador_externo=package_id_o_entidad_id).first()

    if not entidad:
        nombre = nombre_app or package_id_o_entidad_id or f'Canal/Video {video_id}'
        entidad, _ = Entidad.objects.get_or_create(
            tipo_fuente='youtube',
            identificador_externo=video_id,
            defaults={
                'nombre': nombre,
                'categoria': categoria,
                'tipo_entidad': 'app',
                'icono_url': f'https://img.youtube.com/vi/{video_id}/hqdefault.jpg',
            },
        )

    # 2. Descargar comentarios reales filtrados a español
    extraccion = extraer_comentarios_youtube_detalle(
        video_url,
        cantidad=cantidad,
        filtrar_espanol=True,
        allow_demo_fallback=False,
    )
    comentarios_crudos = extraccion['comentarios']

    # 3. Preparar lote de comentarios nuevos sin diagnóstico previo
    pendientes: list[dict[str, Any]] = []
    vistos_en_lote: set[str] = set()
    for item in comentarios_crudos:
        texto = (item.get('text') or '').strip()
        if not texto or len(texto) < 3:
            continue

        cid = item.get('id') or f'yt_{video_id}_{hash(texto)}'
        if cid in vistos_en_lote:
            continue
        vistos_en_lote.add(cid)

        comentario_existente = ComentarioCrudo.objects.filter(
            entidad=entidad,
            identificador_externo=cid,
        ).first()
        if comentario_existente and hasattr(comentario_existente, 'diagnostico'):
            continue

        pendientes.append({
            'cid': cid,
            'texto': texto,
            'author': item.get('author'),
            'existente': comentario_existente,
        })

    # 4. Inferencia en lote con ReviewIQ (una sola llamada matricial para todos los nuevos)
    nuevos_comentarios = 0
    if pendientes:
        model_service.start()
        predictor = model_service.require_predictor()
        predicciones = predictor.predict([p['texto'] for p in pendientes])

        for pendiente, prediccion in zip(pendientes, predicciones):
            estrellas_pred = prediccion['stars']
            probabilidades = prediccion['probabilities']
            confianza = float(probabilidades.get(str(estrellas_pred), 0.5))
            scores = puntuar_dimensiones(pendiente['texto'], estrellas_pred, probabilidades)

            comentario = pendiente['existente']
            if not comentario:
                comentario = ComentarioCrudo.objects.create(
                    entidad=entidad,
                    texto=pendiente['texto'],
                    estrellas_origen=None,
                    fuente='youtube',
                    autor=pendiente['author'],
                    identificador_externo=pendiente['cid'],
                    url_referencia=video_url,
                )

            DiagnosticoIQ.objects.update_or_create(
                comentario=comentario,
                defaults={
                    'estrellas_predichas': estrellas_pred,
                    'probabilidad_mayor': confianza,
                    'sentimiento_global': scores['sentimiento_global'],
                    'atencion_cliente_score': scores['atencion_cliente_score'],
                    'envio_logistica_score': scores['envio_logistica_score'],
                    'calidad_producto_score': scores['calidad_producto_score'],
                    'precio_valor_score': scores['precio_valor_score'],
                    'ux_bugs_score': scores['ux_bugs_score'],
                },
            )
            nuevos_comentarios += 1

    # 5. Recalcular el Semáforo de Experiencia
    todos_diagnosticos = DiagnosticoIQ.objects.filter(comentario__entidad=entidad)
    semaforo = calcular_semaforo_entidad(todos_diagnosticos)

    total = todos_diagnosticos.count()
    promedio = (sum(d.estrellas_predichas for d in todos_diagnosticos) / total) if total > 0 else 0.0

    return {
        'status': 'success',
        'entidad': entidad,
        'video_id': video_id,
        'video_url': video_url,
        'fuente_extraccion': extraccion['fuente_extraccion'],
        'descartados_idioma': extraccion['descartados_idioma'],
        'nuevos_comentarios': nuevos_comentarios,
        'total_procesadas': total,
        'calificacion_promedio': round(promedio, 1),
        'semaforo': semaforo,
    }
