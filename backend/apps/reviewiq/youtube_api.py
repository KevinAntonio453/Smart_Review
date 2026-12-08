"""Cliente ligero para YouTube Data API v3 con caché en memoria y filtro de idioma español."""

from __future__ import annotations

import html
import logging
import re
import time
from functools import lru_cache
from threading import Lock
from typing import Any

import requests
from django.conf import settings
from lingua import Language, LanguageDetectorBuilder

logger = logging.getLogger('reviewiq.youtube_api')

YOUTUBE_API_BASE = 'https://www.googleapis.com/youtube/v3'
DEFAULT_TIMEOUT_SECONDS = 10
SEARCH_CACHE_TTL_SECONDS = 1800  # 30 minutos para proteger cuota de search.list (100 u.)
COMMENTS_CACHE_TTL_SECONDS = 900  # 15 minutos para evitar descargas repetidas


class YouTubeAPIError(RuntimeError):
    """Error base al consultar YouTube."""


class YouTubeConfigError(YouTubeAPIError):
    """Falta o es inválida la configuración de YOUTUBE_API_KEY."""


class YouTubeQuotaExceededError(YouTubeAPIError):
    """Se agotó la cuota diaria de YouTube Data API v3."""


class YouTubeCommentsDisabledError(YouTubeAPIError):
    """El video tiene los comentarios deshabilitados por su autor."""


class YouTubeVideoNotFoundError(YouTubeAPIError):
    """El video no existe o no es público."""


_cache_lock = Lock()
_search_cache: dict[tuple[str, int, str], tuple[float, list[dict[str, Any]]]] = {}
_comments_cache: dict[tuple[str, int], tuple[float, list[dict[str, Any]]]] = {}


def limpiar_cache_youtube() -> None:
    """Limpia la caché en memoria de búsquedas y comentarios (útil en pruebas)."""
    with _cache_lock:
        _search_cache.clear()
        _comments_cache.clear()


_URL_RE = re.compile(r'https?://\S+|www\.\S+', re.IGNORECASE)


@lru_cache(maxsize=1)
def _get_language_detector():
    """Inicializa una sola vez el detector de idioma con lingua."""
    return LanguageDetectorBuilder.from_languages(
        Language.SPANISH,
        Language.ENGLISH,
        Language.PORTUGUESE,
        Language.FRENCH,
        Language.GERMAN,
        Language.ITALIAN,
    ).build()


def es_comentario_espanol(texto: str) -> bool:
    """Determina si un comentario está en español usando lingua.

    Descarta comentarios en inglés, portugués u otros idiomas (o sin texto útil)
    antes de enviarlos al modelo entrenado exclusivamente en español.
    """
    if not isinstance(texto, str):
        return False

    limpio = _URL_RE.sub(' ', texto).strip()
    if len(limpio) < 2:
        return False

    idioma = _get_language_detector().detect_language_of(limpio)
    if idioma == Language.SPANISH:
        return True
    else:
        return False


def filtrar_comentarios_espanol(comentarios: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Filtra una lista de comentarios conservando solo los escritos en español.

    Retorna una tupla `(comentarios_espanol, cantidad_descartados)`.
    """
    validos: list[dict[str, Any]] = []
    descartados = 0
    for item in comentarios:
        texto = (item.get('text') or '').strip()
        if es_comentario_espanol(texto):
            validos.append(item)
        else:
            descartados += 1
    return validos, descartados


TERMINOS_VIDEO_META = (
    'buen video',
    'excelente video',
    'gran video',
    'gracias por el video',
    'saludos desde',
    'saludos a todos',
    'primer comentario',
    'me suscribo',
    'nuevo suscriptor',
    'like si',
    'qué canción',
    'que cancion',
    'qué música',
    'que musica',
    'mirando el video',
    'viendo el video',
    'esperando mi',
    'esperando la mia',
    'esperando la mía',
    'buen canal',
    'buena edición',
    'buena edicion',
    'quien más',
    'quien mas',
)

TERMINOS_OPINION_PRODUCTO = (
    'calidad',
    'precio',
    'vale la pena',
    'funciona',
    'problema',
    'problemas',
    'falla',
    'fallo',
    'fallos',
    'recomiendo',
    'recomendable',
    'excelente',
    'bueno',
    'buena',
    'malo',
    'mala',
    'pésimo',
    'pesimo',
    'horrible',
    'perfecto',
    'perfecta',
    'increíble',
    'increible',
    'lento',
    'rápido',
    'rapido',
    'rápida',
    'rapida',
    'ruido',
    'ruidosa',
    'silenciosa',
    'material',
    'materiales',
    'batería',
    'bateria',
    'pantalla',
    'soporte',
    'garantía',
    'garantia',
    'impresora',
    'imprime',
    'impresión',
    'impresion',
    'boquilla',
    'nozzle',
    'cama',
    'capa',
    'precisión',
    'precision',
    'experiencia',
    'comprar',
    'compré',
    'compre',
    'dinero',
    'caro',
    'cara',
    'barato',
    'barata',
    'defectuoso',
    'durabilidad',
    'mejor',
    'peor',
    'producto',
)


def filtrar_comentarios_relevantes(
    comentarios: list[dict[str, Any]],
    producto: str = '',
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Filtra comentarios por puntaje de relevancia (producto vs. ruido de video).

    Regla:
    - Si tiene términos de meta-video y ninguno de producto/opinión, se descarta como `sobre_video`.
    - Si es demasiado corto sin señales de opinión, se descarta como `spam_corto`.
    - Comentarios que mencionan el video Y además opinan del producto sobreviven.
    - Asigna `relevancia` (`1.0` con señales de producto, `0.6` neutro).
    """
    tokens_producto = [
        tok.strip().lower()
        for tok in producto.split()
        if len(tok.strip()) >= 3
    ]
    validos: list[dict[str, Any]] = []
    desglose = {'sobre_video': 0, 'spam_corto': 0}

    for item in comentarios:
        texto = (item.get('text') or '').strip()
        lower = texto.lower()

        puntos_producto = sum(1 for term in TERMINOS_OPINION_PRODUCTO if term in lower)
        puntos_producto += sum(1 for tok in tokens_producto if tok in lower)
        puntos_video = sum(1 for term in TERMINOS_VIDEO_META if term in lower)

        if len(texto) < 12 or (len(texto.split()) < 3 and puntos_producto == 0):
            desglose['spam_corto'] += 1
            continue

        if puntos_video > 0 and puntos_producto == 0:
            desglose['sobre_video'] += 1
            continue

        relevancia = 1.0 if puntos_producto > 0 else 0.6
        validos.append({**item, 'relevancia': relevancia})

    # Respaldo: si todos fueron descartados, conservar los originales con peso bajo para no devolver vacío.
    if not validos and comentarios:
        validos = [{**item, 'relevancia': 0.5} for item in comentarios]
        desglose = {'sobre_video': 0, 'spam_corto': 0}

    return validos, desglose


def _raise_for_youtube_error(response: requests.Response, context: str) -> None:
    """Traduce errores HTTP de YouTube Data API v3 en excepciones tipadas."""
    try:
        payload = response.json()
    except ValueError:
        payload = {}

    error_info = payload.get('error', {})
    message = error_info.get('message') or response.text[:200] or f'HTTP {response.status_code}'
    reasons = {
        err.get('reason', '')
        for err in error_info.get('errors', [])
        if isinstance(err, dict)
    }

    if response.status_code == 403:
        if 'commentsDisabled' in reasons or 'disabled comments' in message.lower():
            raise YouTubeCommentsDisabledError(f'Comentarios deshabilitados ({context}): {message}')
        if reasons & {'quotaExceeded', 'dailyLimitExceeded', 'rateLimitExceeded'}:
            raise YouTubeQuotaExceededError(f'Cuota de YouTube Data API agotada ({context}): {message}')
        if reasons & {'keyInvalid', 'accessNotConfigured', 'forbidden'}:
            raise YouTubeConfigError(f'Error de configuración o permisos en YOUTUBE_API_KEY ({context}): {message}')

    if response.status_code == 400 and 'keyInvalid' in reasons:
        raise YouTubeConfigError(f'YOUTUBE_API_KEY inválida ({context}): {message}')

    if response.status_code == 404 or 'videoNotFound' in reasons:
        raise YouTubeVideoNotFoundError(f'Video no encontrado ({context}): {message}')

    raise YouTubeAPIError(f'Error de YouTube API ({response.status_code}) en {context}: {message}')


def _require_api_key(api_key: str | None = None) -> str:
    key = (api_key if api_key is not None else getattr(settings, 'YOUTUBE_API_KEY', '')).strip()
    if not key:
        raise YouTubeConfigError(
            'YOUTUBE_API_KEY no está configurada en backend/.env.'
        )
    return key


def buscar_videos_youtube_api(
    query: str,
    max_results: int = 5,
    lang: str = 'es',
    api_key: str | None = None,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    """Busca videos públicos en YouTube en español y consulta sus estadísticas.

    Usa `search.list` + `videos.list` para devolver únicamente videos con
    comentarios habilitados (`commentCount > 0`), protegiendo la cuota con caché.
    """
    clean_query = (query or '').strip()
    if not clean_query:
        raise ValueError('La consulta de búsqueda no puede estar vacía.')

    bounded_results = max(1, min(int(max_results), 10))
    clean_lang = (lang or 'es').strip() or 'es'
    cache_key = (clean_query.lower(), bounded_results, clean_lang)

    if use_cache:
        with _cache_lock:
            cached = _search_cache.get(cache_key)
            if cached and (time.monotonic() - cached[0]) < SEARCH_CACHE_TTL_SECONDS:
                logger.info('youtube_search_cache_hit query=%r', clean_query)
                return [dict(item) for item in cached[1]]

    key = _require_api_key(api_key)
    search_limit = min(bounded_results * 2, 10)

    try:
        search_resp = requests.get(
            f'{YOUTUBE_API_BASE}/search',
            params={
                'key': key,
                'q': clean_query,
                'part': 'snippet',
                'type': 'video',
                'relevanceLanguage': clean_lang,
                'maxResults': search_limit,
                'order': 'relevance',
            },
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise YouTubeAPIError(f'Error de red al buscar videos en YouTube: {exc}') from exc

    if not search_resp.ok:
        _raise_for_youtube_error(search_resp, 'search.list')

    items = search_resp.json().get('items', [])
    candidate_ids: list[str] = []
    snippet_fallback: dict[str, dict[str, Any]] = {}

    for item in items:
        vid = (item.get('id') or {}).get('videoId')
        if vid and vid not in snippet_fallback:
            candidate_ids.append(vid)
            snippet_fallback[vid] = item.get('snippet') or {}

    if not candidate_ids:
        return []

    # Consultar videos.list (1 unidad total) para obtener commentCount real
    try:
        details_resp = requests.get(
            f'{YOUTUBE_API_BASE}/videos',
            params={
                'key': key,
                'id': ','.join(candidate_ids),
                'part': 'snippet,statistics',
            },
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise YouTubeAPIError(f'Error de red al consultar detalles de videos en YouTube: {exc}') from exc

    if not details_resp.ok:
        _raise_for_youtube_error(details_resp, 'videos.list')

    details_by_id = {
        item.get('id'): item
        for item in details_resp.json().get('items', [])
        if item.get('id')
    }

    resultados: list[dict[str, Any]] = []
    for vid in candidate_ids:
        detail = details_by_id.get(vid, {})
        snippet = detail.get('snippet') or snippet_fallback.get(vid, {})
        stats = detail.get('statistics') or {}

        raw_comment_count = stats.get('commentCount')
        if raw_comment_count is None:
            # Si YouTube oculta commentCount suele estar deshabilitado o vacío
            continue
        comment_count = int(raw_comment_count)
        if comment_count <= 0:
            continue

        thumbnails = snippet.get('thumbnails') or {}
        thumb_url = (
            (thumbnails.get('high') or {}).get('url')
            or (thumbnails.get('medium') or {}).get('url')
            or (thumbnails.get('default') or {}).get('url')
            or f'https://img.youtube.com/vi/{vid}/hqdefault.jpg'
        )

        resultados.append({
            'video_id': vid,
            'url': f'https://www.youtube.com/watch?v={vid}',
            'title': html.unescape(snippet.get('title') or f'Video {vid}'),
            'channel': html.unescape(snippet.get('channelTitle') or ''),
            'published_at': snippet.get('publishedAt') or '',
            'thumbnail': thumb_url,
            'comment_count': comment_count,
            'view_count': int(stats.get('viewCount') or 0),
            'default_language': snippet.get('defaultAudioLanguage') or snippet.get('defaultLanguage') or '',
        })
        if len(resultados) >= bounded_results:
            break

    if use_cache:
        with _cache_lock:
            _search_cache[cache_key] = (time.monotonic(), [dict(item) for item in resultados])

    return resultados


def obtener_comentarios_youtube_api(
    video_id: str,
    cantidad: int = 25,
    api_key: str | None = None,
    use_cache: bool = True,
) -> list[dict[str, Any]]:
    """Descarga comentarios principales públicos de un video vía YouTube Data API v3."""
    clean_id = (video_id or '').strip()
    if not clean_id:
        raise ValueError('El video_id es obligatorio.')

    bounded_count = max(1, min(int(cantidad), 100))
    cache_key = (clean_id, bounded_count)

    if use_cache:
        with _cache_lock:
            cached = _comments_cache.get(cache_key)
            if cached and (time.monotonic() - cached[0]) < COMMENTS_CACHE_TTL_SECONDS:
                logger.info('youtube_comments_cache_hit video_id=%s', clean_id)
                return [dict(item) for item in cached[1]]

    key = _require_api_key(api_key)

    try:
        resp = requests.get(
            f'{YOUTUBE_API_BASE}/commentThreads',
            params={
                'key': key,
                'videoId': clean_id,
                'part': 'snippet',
                'textFormat': 'plainText',
                'order': 'relevance',
                'maxResults': bounded_count,
            },
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise YouTubeAPIError(f'Error de red al descargar comentarios de YouTube ({clean_id}): {exc}') from exc

    if not resp.ok:
        _raise_for_youtube_error(resp, f'commentThreads.list video={clean_id}')

    comentarios: list[dict[str, Any]] = []
    for item in resp.json().get('items', []):
        top_comment = ((item.get('snippet') or {}).get('topLevelComment') or {})
        snippet = top_comment.get('snippet') or {}
        texto = (snippet.get('textDisplay') or '').strip()
        if not texto:
            continue
        comentarios.append({
            'id': str(top_comment.get('id') or item.get('id') or f'yt_{clean_id}_{len(comentarios)}'),
            'author': snippet.get('authorDisplayName') or 'Usuario de YouTube',
            'text': texto,
            'time': snippet.get('publishedAt') or '',
            'likes': int(snippet.get('likeCount') or 0),
        })
        if len(comentarios) >= bounded_count:
            break

    if use_cache and comentarios:
        with _cache_lock:
            _comments_cache[cache_key] = (time.monotonic(), [dict(item) for item in comentarios])

    return comentarios
