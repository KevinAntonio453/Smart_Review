"""Servicio compartido de predicción por lotes usando el modelo entrenado de ReviewIQ."""

from __future__ import annotations

import time
from typing import Any

from backend.api.serializers import BatchReviewRequestSerializer
from backend.api.service import model_service


def predecir_por_lote(texts: list[str], service: Any = None) -> dict[str, Any]:
    """Valida y clasifica un lote de reseñas usando el servicio oficial del modelo.

    Reutilizada tanto por `BatchPredictView` (`/api/v1/predict/batch/`) como por
    la herramienta `clasificar_comentarios_reviewiq` del agente.
    """
    entry = BatchReviewRequestSerializer(data={'texts': texts})
    entry.is_valid(raise_exception=True)
    validated_texts = entry.validated_data['texts']

    active_service = service if service is not None else model_service
    with active_service.inference() as predictor:
        started = time.perf_counter()
        raw_predictions = predictor.predict(validated_texts)
        elapsed_ms = (time.perf_counter() - started) * 1000
        expected_model_id = predictor.manifest['model_id']
        for item in raw_predictions:
            if item['model_id'] != expected_model_id:
                raise RuntimeError('La predicción no corresponde al modelo activo.')

    predictions = [
        {**item, 'label': item['stars'] - 1, 'inference_ms': elapsed_ms / len(validated_texts)}
        for item in raw_predictions
    ]
    return {
        'predictions': predictions,
        'count': len(predictions),
        'total_inference_ms': elapsed_ms,
    }
