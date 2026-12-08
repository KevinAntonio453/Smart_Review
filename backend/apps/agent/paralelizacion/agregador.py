"""Agregador determinista para resultados paralelos (Patrón Paralelización).

Equivalente en ReviewIQ de `08-paralelizacion/agregador.py`:
- Consolida en Python puro (sin errores aritméticos del LLM) el promedio de
  estrellas, distribución 1-5★, porcentajes y comparativa entre dos productos.
"""

from __future__ import annotations

import statistics
from typing import Any


def agregar_metricas_producto(
    producto: str,
    videos_usados: list[dict[str, Any]],
    comentarios: list[dict[str, Any]],
    predicciones: list[dict[str, Any]],
    descartados_idioma: int = 0,
    descartados_ruido: dict[str, int] | None = None,
    model_id: str = '',
) -> dict[str, Any]:
    """Calcula estadísticas ponderadas y robustas en Python puro."""
    distribucion = {'1': 0, '2': 0, '3': 0, '4': 0, '5': 0}
    total = len(predicciones)
    suma_ponderada = 0.0
    suma_pesos = 0.0
    estrellas_lista: list[int] = []

    clasificados: list[dict[str, Any]] = []
    positivos: list[tuple[float, str]] = []
    criticos: list[tuple[float, str]] = []

    for comentario, pred in zip(comentarios, predicciones):
        stars = int(pred['stars'])
        probs = pred.get('probabilities') or {}
        confianza = float(probs.get(str(stars), 0.0))
        relevancia = float(comentario.get('relevancia', 1.0))

        # Valor esperado continuo cuando están las 5 probabilidades; respaldo a estrella entera en mocks parciales.
        if len(probs) == 5 and 0.98 <= sum(float(v) for v in probs.values()) <= 1.02:
            score_esperado = sum(int(k) * float(v) for k, v in probs.items())
        else:
            score_esperado = float(stars)

        peso = round(relevancia * max(confianza, 0.2), 4)

        distribucion[str(stars)] = distribucion.get(str(stars), 0) + 1
        suma_ponderada += score_esperado * peso
        suma_pesos += peso
        estrellas_lista.append(stars)

        texto = comentario.get('text', '')
        clasificados.append({
            'author': comentario.get('author', 'Usuario de YouTube'),
            'text': texto,
            'likes': int(comentario.get('likes') or 0),
            'stars': stars,
            'confianza': round(confianza, 3),
            'relevancia': round(relevancia, 2),
            'peso': round(peso, 2),
        })

        if stars >= 4:
            positivos.append((confianza, texto))
        elif stars <= 2:
            criticos.append((confianza, texto))

    promedio = round(suma_ponderada / suma_pesos, 2) if suma_pesos > 0 else 0.0
    mediana = round(float(statistics.median(estrellas_lista)), 2) if estrellas_lista else 0.0
    positivas_n = distribucion['4'] + distribucion['5']
    neutras_n = distribucion['3']
    criticas_n = distribucion['1'] + distribucion['2']

    positivos.sort(key=lambda item: item[0], reverse=True)
    criticos.sort(key=lambda item: item[0], reverse=True)

    ruido = {
        'sobre_video': int((descartados_ruido or {}).get('sobre_video', 0)),
        'spam_corto': int((descartados_ruido or {}).get('spam_corto', 0)),
    }

    return {
        'producto': producto,
        'model_id': model_id,
        'total_comentarios': total,
        'descartados_idioma': descartados_idioma,
        'descartados_ruido': ruido,
        'promedio_estrellas': promedio,
        'mediana_estrellas': mediana,
        'distribucion_estrellas': distribucion,
        'positivas_pct': round((positivas_n / total) * 100, 1) if total > 0 else 0.0,
        'neutras_pct': round((neutras_n / total) * 100, 1) if total > 0 else 0.0,
        'criticas_pct': round((criticas_n / total) * 100, 1) if total > 0 else 0.0,
        'videos_usados': [
            {
                'video_id': v.get('video_id', ''),
                'title': v.get('title', ''),
                'channel': v.get('channel', ''),
                'url': v.get('url', ''),
                'thumbnail': v.get('thumbnail', ''),
                'comment_count': int(v.get('comment_count') or 0),
            }
            for v in videos_usados
        ],
        'muestras_positivas': [t for _, t in positivos[:3]],
        'muestras_criticas': [t for _, t in criticos[:3]],
        'comentarios_clasificados': clasificados[:15],
    }


def construir_comparativa(metrica_a: dict[str, Any], metrica_b: dict[str, Any]) -> dict[str, Any]:
    """Compara objetivamente las métricas reales de dos productos."""
    prom_a = float(metrica_a.get('promedio_estrellas') or 0.0)
    prom_b = float(metrica_b.get('promedio_estrellas') or 0.0)
    diferencia = round(abs(prom_a - prom_b), 2)

    if prom_a > prom_b:
        ganador = metrica_a['producto']
    elif prom_b > prom_a:
        ganador = metrica_b['producto']
    else:
        ganador = 'Empate'

    return {
        'producto_a': metrica_a['producto'],
        'producto_b': metrica_b['producto'],
        'promedio_a': prom_a,
        'promedio_b': prom_b,
        'diferencia_estrellas': diferencia,
        'positivas_a_pct': metrica_a.get('positivas_pct', 0.0),
        'positivas_b_pct': metrica_b.get('positivas_pct', 0.0),
        'criticas_a_pct': metrica_a.get('criticas_pct', 0.0),
        'criticas_b_pct': metrica_b.get('criticas_pct', 0.0),
        'ganador_estrellas': ganador,
    }
