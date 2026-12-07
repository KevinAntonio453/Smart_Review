r"""Runner de consola para probar el agente paso a paso desde la terminal.

Equivalente en ReviewIQ de `01-tool-use/main.py`:
    .\.venv\Scripts\python.exe -m backend.apps.agent.main
    .\.venv\Scripts\python.exe -m backend.apps.agent.main "¿Vale la pena la Creality K1?"
    .\.venv\Scripts\python.exe -m backend.apps.agent.main --traza "¿Qué opina la gente de Bambu Lab A1?"
    .\.venv\Scripts\python.exe -m backend.apps.agent.main --contrato
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')
import django
django.setup()

from backend.apps.agent.tool_agent import AgenteToolUse
from backend.apps.agent.tools import crear_registro_herramientas

PREGUNTA_DEMO = '¿Qué opina la gente en YouTube sobre la impresora Bambu Lab A1?'


def leer_argumentos() -> argparse.Namespace:
    """Lee las opciones desde la línea de comandos."""
    parser = argparse.ArgumentParser(description='Prueba de consola para el Agente ReviewIQ.')
    parser.add_argument(
        'pregunta',
        nargs='?',
        default=PREGUNTA_DEMO,
        help='Consulta en lenguaje natural para el agente.',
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


def imprimir_resultado(resultado: dict, mostrar_traza: bool = False) -> None:
    """Imprime de forma clara la respuesta, herramientas usadas, tokens y traza."""
    print('\n=== AGENTE REVIEWIQ (TOOL USE) ===')
    print(f"Estado      : {resultado['status']}")
    print(f"Vueltas     : {resultado['vueltas']}")
    print(f"Herramientas: {resultado['herramientas_ejecutadas']}")

    uso = resultado.get('uso_llm') or {}
    print(
        f"Uso LLM     : {uso.get('llamadas', 0)} llamadas | "
        f"{uso.get('tokens_entrada', 0)} entrada | "
        f"{uso.get('tokens_salida', 0)} salida"
    )

    if mostrar_traza:
        print('\n--- TRAZA DE EJECUCION ---')
        for ev in resultado.get('traza', []):
            prefijo = '[ERROR] ' if ev.get('es_error') else ''
            print(
                f"#{ev['indice']:02d} ({ev['timestamp_ms']:>7.1f} ms) "
                f"[{ev['tipo'].upper()} | {ev['etapa']}] {prefijo}{ev['mensaje']}"
            )

    print('\n--- RESPUESTA FINAL ---')
    print(resultado.get('respuesta', ''))
    print('=======================\n')


def main() -> None:
    """Ejecuta el agente con la pregunta recibida e imprime el resultado."""
    args = leer_argumentos()
    if args.contrato:
        registro = crear_registro_herramientas()
        print(json.dumps(registro.a_api(), ensure_ascii=False, indent=2))
        return

    agente = AgenteToolUse()
    resultado = agente.ejecutar(args.pregunta)
    imprimir_resultado(resultado, mostrar_traza=args.traza)


if __name__ == '__main__':
    main()
