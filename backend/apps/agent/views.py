"""Vistas REST para el Agente Investigador y Comparador de ReviewIQ."""

from __future__ import annotations

from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from backend.apps.agent.orchestrator import AgenteReviewIQ


class AgentQuerySerializer(serializers.Serializer):
    """Esquema de entrada para consultas en lenguaje natural al agente."""

    consulta = serializers.CharField(
        min_length=2,
        max_length=500,
        trim_whitespace=True,
        help_text='Consulta en lenguaje natural para investigar o comparar opiniones en YouTube.',
    )


class AgentQueryView(APIView):
    """POST /api/v1/agent/query/

    Ejecuta el ciclo completo del agente (`Planificador -> Ejecutor paralelo ->
    Sintetizador`) y devuelve respuesta verificable, métricas reales, plan,
    uso de tokens y traza cronológica.
    """

    serializer_class = AgentQuerySerializer

    def post(self, request):
        data = request.data if isinstance(request.data, dict) else {}
        if 'consulta' not in data and 'query' in data:
            data = {**data, 'consulta': data.get('query')}

        serializer = self.serializer_class(data=data)
        if not serializer.is_valid():
            return Response(
                {
                    'status': 'error',
                    'error': 'Consulta inválida. Envía el campo "consulta" con entre 2 y 500 caracteres.',
                    'details': serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        consulta = serializer.validated_data['consulta']
        agente = AgenteReviewIQ()
        resultado = agente.resolver(consulta)

        estado_agente = resultado.get('status')
        if estado_agente == 'prediction_service_error':
            http_status = status.HTTP_503_SERVICE_UNAVAILABLE
        elif estado_agente in {'llm_error', 'youtube_error'}:
            http_status = status.HTTP_502_BAD_GATEWAY
        else:
            http_status = status.HTTP_200_OK

        return Response(resultado, status=http_status)
