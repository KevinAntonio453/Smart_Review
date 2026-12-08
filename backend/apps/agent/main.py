r"""Runner de consola para probar los patrones agénticos 1 por 1 desde la terminal.

Ejemplos de uso:
    .\.venv\Scripts\python.exe -m backend.apps.agent.main --contrato
    .\.venv\Scripts\python.exe -m backend.apps.agent.main --patron tool_use --traza "¿Qué opina la gente de Bambu Lab A1?"
    .\.venv\Scripts\python.exe -m backend.apps.agent.main --patron plan_and_execute --traza "¿Qué opina la gente de Bambu Lab A1?"
    .\.venv\Scripts\python.exe -m backend.apps.agent.main --patron paralelizacion --traza "Compara Bambu Lab A1 vs Creality K1 en YouTube"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
import django
django.setup()

from backend.apps.agent.core import (
    ClienteLLM,
    Traza,
    crear_registro_herramientas,
)
from backend.apps.agent.orchestrator import AgenteReviewIQ
from backend.apps.agent.paralelizacion.ejecutor import Ejecutor
from backend.apps.agent.plan_and_execute.planificador import Planificador
from backend.apps.agent.plan_and_execute.sintetizador import Sintetizador
from backend.apps.agent.tool_use.tool_agent import AgenteToolUse

PREGUNTA_SIMPLE = '¿Qué opina la gente en YouTube sobre la impresora Bambu Lab A1?'
PREGUNTA_COMPARATIVA = 'Compara Bambu Lab A1 vs Creality K1 en YouTube'


def leer_argumentos() -> argparse.Namespace:
    """Lee las opciones desde la línea de comandos."""
    parser = argparse.ArgumentParser(
        description='Prueba individual por patrón agéntico para ReviewIQ.'
    )
    parser.add_argument(
        'pregunta',
        nargs='?',
        default=None,
        help='Consulta en lenguaje natural para el agente.',
    )
    parser.add_argument(
        '--patron',
        choices=['tool_use', 'plan_and_execute', 'paralelizacion'],
        default='tool_use',
        help=(
            'Patrón a probar: tool_use (Patrón 1), '
            'plan_and_execute (Patrón 2 en modo secuencial), '
            'paralelizacion (Patrón 2 + Patrón 3 concurrente).'
        ),
    )
    parser.add_argument(
        '--traza',
        action='store_true',
        help='Muestra cada evento cronológico registrado en Traza.',
    )
    parser.add_argument(
        '--contrato',
        action='store_true',
        help='Muestra el esquema JSON de herramientas que recibe el modelo y termina.',
    )
    return parser.parse_args()


def _imprimir_traza(traza_lista: list[dict[str, Any]]) -> None:
    print('\n--- TRAZA DE EJECUCION ---')
    for ev in traza_lista:
        prefijo = '[ERROR] ' if ev.get('es_error') else ''
        print(
            f"#{ev['indice']:02d} ({ev['timestamp_ms']:>7.1f} ms) "
            f"[{ev['tipo'].upper()} | {ev['etapa']}] {prefijo}{ev['mensaje']}"
        )


def _imprimir_uso(uso: dict[str, Any]) -> None:
    print(
        f"Uso LLM     : {uso.get('llamadas', 0)} llamadas | "
        f"{uso.get('tokens_entrada', 0)} entrada | "
        f"{uso.get('tokens_salida', 0)} salida"
    )


def imprimir_resultado_tool_use(resultado: dict[str, Any], mostrar_traza: bool = False) -> None:
    """Imprime el resultado del Patrón 1 (Tool Use puro)."""
    print('\n=== PATRON 1: TOOL USE ===')
    print(f"Estado      : {resultado['status']}")
    print(f"Vueltas     : {resultado['vueltas']}")
    print(f"Herramientas: {resultado['herramientas_ejecutadas']}")
    _imprimir_uso(resultado.get('uso_llm') or {})

    if mostrar_traza:
        _imprimir_traza(resultado.get('traza', []))

    print('\n--- RESPUESTA FINAL ---')
    print(resultado.get('respuesta', ''))
    print('==========================\n')


def imprimir_resultado_orquestado(
    titulo: str,
    resultado: dict[str, Any],
    mostrar_traza: bool = False,
) -> None:
    """Imprime el resultado de Plan-and-Execute o Paralelización."""
    print(f'\n=== {titulo} ===')
    print(f"Estado      : {resultado['status']}")
    print(f"Flujo       : {resultado['tipo_flujo']}")
    print(f"Replanes    : {resultado.get('replanificaciones', 0)}")
    _imprimir_uso(resultado.get('uso_llm') or {})

    plan = resultado.get('plan') or []
    if plan:
        print('\n--- PLAN GENERADO ---')
        for paso in plan:
            print(f"  {paso['numero']}. [{paso['estado'].upper()}] {paso['descripcion']}")

    paralelo = resultado.get('paralelizacion')
    if paralelo:
        print('\n--- METRICAS DE EJECUCION ---')
        print(
            f"Hilos: {paralelo['hilos']} | "
            f"Reloj: {paralelo['tiempo_reloj_ms']:.1f} ms | "
            f"Secuencial estimado: {paralelo['tiempo_secuencial_estimado_ms']:.1f} ms | "
            f"Ahorro: {paralelo['tiempo_ahorrado_ms']:.1f} ms"
        )

    metricas = resultado.get('metricas_productos') or []
    if metricas:
        print('\n--- METRICAS POR PRODUCTO (MODELO ML) ---')
        for m in metricas:
            print(
                f"  - {m['producto']}: {m['promedio_estrellas']}/5 "
                f"({m['total_comentarios']} comentarios en español, "
                f"{m['descartados_idioma']} descartados)"
            )

    comp = resultado.get('comparativa')
    if comp:
        print('\n--- COMPARATIVA ---')
        print(
            f"Ganador: {comp['ganador_estrellas']} "
            f"({comp['promedio_a']} vs {comp['promedio_b']}, "
            f"diferencia: {comp['diferencia_estrellas']})"
        )

    if mostrar_traza:
        _imprimir_traza(resultado.get('traza', []))

    print('\n--- RESPUESTA FINAL ---')
    print(resultado.get('respuesta', ''))
    print('=====================================\n')


def _ejecutar_plan_and_execute_secuencial(pregunta: str) -> dict[str, Any]:
    """Ejecuta el ciclo Plan-and-Execute forzando max_workers=1 (sin concurrencia)."""
    cliente = ClienteLLM()
    registro = crear_registro_herramientas()
    traza = Traza()
    planificador = Planificador(cliente=cliente, registro=registro)
    ejecutor_secuencial = Ejecutor(
        registro=registro,
        planificador=planificador,
        traza=traza,
        max_workers=1,
    )
    sintetizador = Sintetizador(cliente=cliente)

    agente = AgenteReviewIQ(cliente=cliente, registro=registro, traza=traza)
    agente.planificador = planificador
    agente.ejecutor = ejecutor_secuencial
    agente.sintetizador = sintetizador
    return agente.resolver(pregunta)


def main() -> None:
    """Ejecuta el patrón seleccionado con la pregunta recibida."""
    args = leer_argumentos()
    if args.contrato:
        registro = crear_registro_herramientas()
        print(json.dumps(registro.a_api(), ensure_ascii=False, indent=2))
        return

    pregunta = args.pregunta
    if not pregunta:
        pregunta = PREGUNTA_COMPARATIVA if args.patron == 'paralelizacion' else PREGUNTA_SIMPLE

    if args.patron == 'tool_use':
        resultado = AgenteToolUse().ejecutar(pregunta)
        imprimir_resultado_tool_use(resultado, mostrar_traza=args.traza)
        return

    if args.patron == 'plan_and_execute':
        resultado = _ejecutar_plan_and_execute_secuencial(pregunta)
        imprimir_resultado_orquestado(
            'PATRON 2: PLAN-AND-EXECUTE (SECUENCIAL)',
            resultado,
            mostrar_traza=args.traza,
        )
        return

    resultado = AgenteReviewIQ().resolver(pregunta)
    imprimir_resultado_orquestado(
        'PATRON 3: PARALELIZACION + PLAN-AND-EXECUTE',
        resultado,
        mostrar_traza=args.traza,
    )


if __name__ == '__main__':
    main()
