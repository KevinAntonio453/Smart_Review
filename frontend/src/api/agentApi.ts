export type AgentFlowType =
  | 'investigacion_simple'
  | 'comparativa'
  | 'incompleta'
  | 'fuera_de_alcance'
  | string

export type AgentStatus =
  | 'success'
  | 'needs_input'
  | 'out_of_scope'
  | 'prediction_service_error'
  | 'llm_error'
  | 'youtube_error'
  | 'error'

export interface AgentPlanStep {
  numero: number
  descripcion: string
  estado: 'pendiente' | 'completado' | 'fallido' | string
  resultado: string | null
}

export interface AgentVideoItem {
  video_id: string
  title: string
  channel: string
  url: string
  thumbnail: string
  comment_count: number
}

export interface AgentClassifiedComment {
  author: string
  text: string
  likes: number
  stars: number
  confianza: number
  relevancia?: number
  peso?: number
}

export interface AgentProductMetrics {
  producto: string
  model_id: string
  total_comentarios: number
  descartados_idioma: number
  descartados_ruido?: {
    sobre_video: number
    spam_corto: number
  }
  promedio_estrellas: number
  mediana_estrellas?: number
  distribucion_estrellas: Record<string, number>
  positivas_pct: number
  neutras_pct: number
  criticas_pct: number
  videos_usados: AgentVideoItem[]
  muestras_positivas: string[]
  muestras_criticas: string[]
  comentarios_clasificados: AgentClassifiedComment[]
}

export interface AgentComparison {
  producto_a: string
  producto_b: string
  promedio_a: number
  promedio_b: number
  diferencia_estrellas: number
  positivas_a_pct: number
  positivas_b_pct: number
  criticas_a_pct: number
  criticas_b_pct: number
  ganador_estrellas: string
}

export interface AgentParallelInfo {
  hilos: number
  tiempo_reloj_ms: number
  tiempo_secuencial_estimado_ms: number
  tiempo_ahorrado_ms: number
}

export interface AgentLLMUsage {
  llamadas: number
  tokens_entrada: number
  tokens_salida: number
  por_modelo?: Record<string, number>
}

export interface AgentTraceEvent {
  indice: number
  tipo: string
  etapa: string
  mensaje: string
  datos?: unknown
  es_error: boolean
  timestamp_ms: number
}

export interface AgentQueryResponse {
  status: AgentStatus
  tipo_flujo: AgentFlowType
  respuesta: string
  plan: AgentPlanStep[]
  replanificaciones: number
  metricas_productos: AgentProductMetrics[]
  comparativa: AgentComparison | null
  paralelizacion: AgentParallelInfo | null
  uso_llm: AgentLLMUsage
  traza: AgentTraceEvent[]
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/$/, '')

export async function queryAgent(consulta: string): Promise<AgentQueryResponse> {
  const res = await fetch(`${API_BASE}/agent/query/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ consulta }),
  })

  const data = await res.json().catch(() => null)
  if (!data || typeof data !== 'object') {
    throw new Error(`Error HTTP ${res.status} al comunicarse con el agente.`)
  }

  // Si es un error de validación 400 del serializer, lanzamos el mensaje legible.
  if (res.status === 400 && data.error) {
    throw new Error(String(data.error))
  }

  // Para 200, 502 y 503 el backend devuelve la estructura completa con traza y plan.
  if ('status' in data && 'respuesta' in data) {
    return data as AgentQueryResponse
  }

  throw new Error(data.error || `Error inesperado (${res.status}) en /agent/query/.`)
}
