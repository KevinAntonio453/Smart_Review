import { useEffect, useState } from 'react'
import { queryAgent } from '../api/agentApi'
import type {
  AgentProductMetrics,
  AgentQueryResponse,
  AgentStatus,
  AgentTraceEvent,
} from '../api/agentApi'
import { AgentParticleOrb } from '../components/AgentParticleOrb'
import type { UserSession } from '../types/reviewHome'

interface YouTubePageProps {
  user?: UserSession | null
}

interface HistoryEntry {
  consulta: string
  resultado: AgentQueryResponse
  fecha: string
}

type CommentFilter = 'todos' | 'positivos' | 'neutros' | 'criticos'
type TraceFilter = 'todos' | 'herramientas' | 'errores'

const HISTORY_KEY = 'reviewiq_agent_history'
const MAX_HISTORY = 4

const ETAPAS_CARGA = [
  '1. Evaluando intención y alcance de la consulta...',
  '2. Planificando pasos de investigación (Plan-and-Execute)...',
  '3. Consultando YouTube, filtrando idioma/relevancia y clasificando con ML...',
  '4. Consolidando métricas ponderadas y sintetizando respuesta...',
]

const EJEMPLOS_RAPIDOS = [
  {
    etiqueta: '1 producto (Tool Use + ML)',
    consulta: '¿Qué opina la gente en YouTube sobre Bambu Lab A1?',
  },
  {
    etiqueta: 'Comparativa en paralelo',
    consulta: 'Compara Bambu Lab A1 vs Creality K1 en YouTube',
  },
  {
    etiqueta: 'Solicitud incompleta',
    consulta: 'Quiero comparar la Creality K1',
  },
  {
    etiqueta: 'Fuera de alcance',
    consulta: 'Dame una receta de majadito boliviano',
  },
]

function loadSessionHistory(): HistoryEntry[] {
  try {
    const raw = sessionStorage.getItem(HISTORY_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function saveSessionHistory(items: HistoryEntry[]) {
  try {
    sessionStorage.setItem(HISTORY_KEY, JSON.stringify(items.slice(0, MAX_HISTORY)))
  } catch {
    // Ignorar si sessionStorage no está disponible
  }
}

function etiquetaEstado(status: AgentStatus): { texto: string; bg: string; color: string; border: string } {
  switch (status) {
    case 'success':
      return {
        texto: 'Completado con datos verificados',
        bg: 'rgba(28, 85, 71, 0.1)',
        color: 'var(--accent)',
        border: 'rgba(28, 85, 71, 0.25)',
      }
    case 'needs_input':
      return {
        texto: 'Requiere aclaración del usuario',
        bg: 'rgba(144, 96, 25, 0.1)',
        color: 'var(--gold)',
        border: 'rgba(144, 96, 25, 0.28)',
      }
    case 'out_of_scope':
      return {
        texto: 'Fuera de alcance',
        bg: 'rgba(103, 115, 107, 0.12)',
        color: 'var(--muted)',
        border: 'var(--line)',
      }
    case 'prediction_service_error':
    case 'llm_error':
    case 'youtube_error':
    case 'error':
    default:
      return {
        texto:
          status === 'prediction_service_error'
            ? 'Servicio de predicción no disponible'
            : 'Error controlado en herramienta externa',
        bg: 'rgba(158, 54, 45, 0.08)',
        color: 'var(--error)',
        border: 'rgba(158, 54, 45, 0.28)',
      }
  }
}

function traceColor(ev: AgentTraceEvent): string {
  if (ev.es_error) return 'var(--error)'
  if (ev.tipo === 'accion') return 'var(--accent)'
  if (ev.tipo === 'observacion') return '#2f6f5e'
  if (ev.tipo === 'nota') return 'var(--gold)'
  return 'var(--muted)'
}

function ProductMetricsCard({ metrica }: { metrica: AgentProductMetrics }) {
  const [commentFilter, setCommentFilter] = useState<CommentFilter>('todos')
  const total = metrica.total_comentarios || 1
  const niveles = ['5', '4', '3', '2', '1']
  const sobreVideo = metrica.descartados_ruido?.sobre_video || 0
  const spamCorto = metrica.descartados_ruido?.spam_corto || 0
  const totalExcluidos = metrica.descartados_idioma + sobreVideo + spamCorto

  const comentariosBase = metrica.comentarios_clasificados || []
  const counts = {
    todos: comentariosBase.length,
    positivos: comentariosBase.filter((c) => c.stars >= 4).length,
    neutros: comentariosBase.filter((c) => c.stars === 3).length,
    criticos: comentariosBase.filter((c) => c.stars <= 2).length,
  }

  const comentariosFiltrados = comentariosBase.filter((c) => {
    if (commentFilter === 'positivos') return c.stars >= 4
    if (commentFilter === 'neutros') return c.stars === 3
    if (commentFilter === 'criticos') return c.stars <= 2
    return true
  })

  return (
    <div
      className="yt-card-enter"
      style={{
        background: 'var(--surface)',
        border: '1px solid var(--line)',
        borderRadius: '14px',
        padding: '20px',
        display: 'flex',
        flexDirection: 'column',
        gap: '16px',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px', flexWrap: 'wrap' }}>
        <div>
          <span
            style={{
              fontSize: '11px',
              fontWeight: 700,
              color: 'var(--accent)',
              textTransform: 'uppercase',
              letterSpacing: '0.5px',
            }}
          >
            Producto analizado
          </span>
          <h3 style={{ margin: '2px 0 4px', fontSize: '18px', fontWeight: 700, color: 'var(--ink)' }}>
            {metrica.producto}
          </h3>
          <div style={{ fontSize: '12px', color: 'var(--muted)' }}>
            Clasificados: {metrica.total_comentarios}
            {totalExcluidos > 0
              ? ` · Excluidos: ${totalExcluidos} (idioma: ${metrica.descartados_idioma}, sin opinión/video: ${sobreVideo}, cortos: ${spamCorto})`
              : ''}
          </div>
        </div>

        <div
          style={{
            background: 'var(--accent-soft)',
            border: '1px solid rgba(28, 85, 71, 0.2)',
            borderRadius: '10px',
            padding: '10px 14px',
            textAlign: 'right',
          }}
        >
          <div style={{ fontSize: '22px', fontWeight: 800, color: 'var(--accent)', lineHeight: 1.1 }}>
            {metrica.promedio_estrellas.toFixed(2)} / 5
          </div>
          <div style={{ fontSize: '11px', color: 'var(--muted)', marginTop: '2px' }}>
            Promedio ponderado ML
            {typeof metrica.mediana_estrellas === 'number'
              ? ` · Mediana ${metrica.mediana_estrellas.toFixed(1)}`
              : ''}
          </div>
        </div>
      </div>

      {/* Porcentajes resumen */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '10px' }}>
        <div style={{ padding: '10px', borderRadius: '8px', background: 'rgba(28, 85, 71, 0.08)' }}>
          <div style={{ fontSize: '11px', color: 'var(--muted)' }}>Positivas (4-5)</div>
          <div style={{ fontSize: '16px', fontWeight: 700, color: 'var(--accent)' }}>{metrica.positivas_pct}%</div>
        </div>
        <div style={{ padding: '10px', borderRadius: '8px', background: 'rgba(144, 96, 25, 0.08)' }}>
          <div style={{ fontSize: '11px', color: 'var(--muted)' }}>Neutras (3)</div>
          <div style={{ fontSize: '16px', fontWeight: 700, color: 'var(--gold)' }}>{metrica.neutras_pct}%</div>
        </div>
        <div style={{ padding: '10px', borderRadius: '8px', background: 'rgba(158, 54, 45, 0.08)' }}>
          <div style={{ fontSize: '11px', color: 'var(--muted)' }}>Críticas (1-2)</div>
          <div style={{ fontSize: '16px', fontWeight: 700, color: 'var(--error)' }}>{metrica.criticas_pct}%</div>
        </div>
      </div>

      {/* Distribución 5 a 1 estrellas */}
      <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
        {niveles.map((nivel) => {
          const count = metrica.distribucion_estrellas?.[nivel] || 0
          const pct = Math.round((count / total) * 100)
          return (
            <div key={nivel} style={{ display: 'grid', gridTemplateColumns: '64px 1fr 48px', alignItems: 'center', gap: '8px', fontSize: '12px' }}>
              <span style={{ color: 'var(--muted)', fontWeight: 600 }}>{nivel} estr.</span>
              <div style={{ height: '8px', background: 'var(--canvas)', borderRadius: '999px', overflow: 'hidden', border: '1px solid var(--line)' }}>
                <div
                  className="yt-bar-fill"
                  style={{
                    width: `${pct}%`,
                    height: '100%',
                    background: Number(nivel) >= 4 ? 'var(--accent)' : Number(nivel) === 3 ? 'var(--gold)' : 'var(--error)',
                  }}
                />
              </div>
              <span style={{ textAlign: 'right', color: 'var(--ink)', fontFamily: 'var(--mono)' }}>{count}</span>
            </div>
          )
        })}
      </div>

      {/* Videos utilizados */}
      {metrica.videos_usados.length > 0 && (
        <div>
          <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--muted)', textTransform: 'uppercase', marginBottom: '8px' }}>
            Videos consultados en YouTube
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {metrica.videos_usados.map((vid) => (
              <a
                key={vid.video_id}
                className="yt-video-link"
                href={vid.url || `https://www.youtube.com/watch?v=${vid.video_id}`}
                target="_blank"
                rel="noreferrer"
                style={{
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  padding: '8px',
                  borderRadius: '8px',
                  border: '1px solid var(--line)',
                  background: 'var(--canvas)',
                  textDecoration: 'none',
                  color: 'var(--ink)',
                }}
              >
                {vid.thumbnail && (
                  <img
                    src={vid.thumbnail}
                    alt={vid.title}
                    style={{ width: '72px', height: '42px', objectFit: 'cover', borderRadius: '6px', flexShrink: 0 }}
                  />
                )}
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontSize: '13px', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {vid.title || vid.video_id}
                  </div>
                  <div style={{ fontSize: '11px', color: 'var(--muted)' }}>
                    {vid.channel || 'Canal de YouTube'} · {vid.comment_count} comentarios totales
                  </div>
                </div>
              </a>
            ))}
          </div>
        </div>
      )}

      {/* Muestra de comentarios clasificados con filtros de polaridad */}
      {comentariosBase.length > 0 && (
        <div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '8px' }}>
            <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--muted)', textTransform: 'uppercase' }}>
              Muestra clasificada ({comentariosFiltrados.length})
            </div>
            <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
              {(
                [
                  { id: 'todos', label: `Todos (${counts.todos})` },
                  { id: 'positivos', label: `Positivos (${counts.positivos})` },
                  { id: 'neutros', label: `Neutros (${counts.neutros})` },
                  { id: 'criticos', label: `Críticos (${counts.criticos})` },
                ] as const
              ).map((tab) => {
                const selected = commentFilter === tab.id
                return (
                  <button
                    key={tab.id}
                    type="button"
                    className="yt-chip"
                    onClick={() => setCommentFilter(tab.id)}
                    style={{
                      padding: '3px 9px',
                      borderRadius: '999px',
                      border: `1px solid ${selected ? 'var(--accent)' : 'var(--line)'}`,
                      background: selected ? 'var(--accent-soft)' : 'var(--canvas)',
                      color: selected ? 'var(--accent)' : 'var(--muted)',
                      fontSize: '11px',
                      fontWeight: selected ? 700 : 500,
                    }}
                  >
                    {tab.label}
                  </button>
                )
              })}
            </div>
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '280px', overflowY: 'auto' }}>
            {comentariosFiltrados.length === 0 ? (
              <div style={{ padding: '12px', fontSize: '12px', color: 'var(--muted)', textAlign: 'center', background: 'var(--canvas)', borderRadius: '8px' }}>
                No hay comentarios en esta categoría dentro de la muestra.
              </div>
            ) : (
              comentariosFiltrados.slice(0, 10).map((c, idx) => (
                <div
                  key={`${metrica.producto}-c-${idx}`}
                  style={{
                    padding: '10px 12px',
                    borderRadius: '8px',
                    border: '1px solid var(--line)',
                    background: 'var(--canvas)',
                    fontSize: '12px',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px', gap: '8px', flexWrap: 'wrap' }}>
                    <strong style={{ color: 'var(--ink)' }}>{c.author}</strong>
                    <span style={{ fontFamily: 'var(--mono)', fontWeight: 700, color: c.stars >= 4 ? 'var(--accent)' : c.stars === 3 ? 'var(--gold)' : 'var(--error)' }}>
                      {c.stars}/5 ({Math.round(c.confianza * 100)}%{typeof c.peso === 'number' ? ` · peso ${c.peso.toFixed(2)}` : ''})
                    </span>
                  </div>
                  <div style={{ color: 'var(--ink)' }}>{c.text}</div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function TraceEventRow({ ev }: { ev: AgentTraceEvent }) {
  const tieneDatos = ev.datos !== undefined && ev.datos !== null
  return (
    <div
      style={{
        padding: '10px 12px',
        borderRadius: '8px',
        border: `1px solid ${ev.es_error ? 'rgba(158, 54, 45, 0.35)' : 'var(--line)'}`,
        background: ev.es_error ? 'rgba(158, 54, 45, 0.06)' : 'var(--canvas)',
        fontSize: '12px',
      }}
    >
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', marginBottom: '4px' }}>
        <span style={{ fontWeight: 700, color: traceColor(ev), textTransform: 'uppercase', fontSize: '10px' }}>
          #{ev.indice} · {ev.tipo} · {ev.etapa}
        </span>
        <span style={{ fontFamily: 'var(--mono)', fontSize: '10px', color: 'var(--muted)' }}>
          {ev.timestamp_ms.toFixed(0)} ms
        </span>
      </div>
      <div style={{ color: 'var(--ink)', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{ev.mensaje}</div>
      {tieneDatos && (
        <details style={{ marginTop: '6px' }}>
          <summary style={{ cursor: 'pointer', fontSize: '11px', color: 'var(--muted)' }}>
            Ver detalle técnico JSON
          </summary>
          <pre
            style={{
              margin: '6px 0 0',
              padding: '8px',
              borderRadius: '6px',
              background: 'var(--surface)',
              border: '1px solid var(--line)',
              fontSize: '11px',
              fontFamily: 'var(--mono)',
              overflowX: 'auto',
              whiteSpace: 'pre-wrap',
            }}
          >
            {JSON.stringify(ev.datos, null, 2)}
          </pre>
        </details>
      )}
    </div>
  )
}

function LoadingSkeletonGrid({ stageIndex }: { stageIndex: number }) {
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
      {/* Stepper visual de 4 fases */}
      <div
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--line)',
          borderRadius: '14px',
          padding: '16px 20px',
          display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))',
          gap: '10px',
        }}
      >
        {['1. Evaluación', '2. Planificación', '3. YouTube + Filtro + ML', '4. Síntesis'].map((label, idx) => {
          const done = idx < stageIndex
          const current = idx === stageIndex
          return (
            <div
              key={label}
              style={{
                padding: '8px 10px',
                borderRadius: '8px',
                border: `1px solid ${current ? 'var(--accent)' : 'var(--line)'}`,
                background: current ? 'var(--accent-soft)' : done ? 'rgba(28, 85, 71, 0.05)' : 'var(--canvas)',
                fontSize: '12px',
                fontWeight: current ? 700 : 500,
                color: current || done ? 'var(--accent)' : 'var(--muted)',
              }}
            >
              {label}
            </div>
          )
        })}
      </div>

      {/* Skeleton cards */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '20px' }}>
        <div style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: '14px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div className="yt-skeleton" style={{ height: '18px', width: '42%' }} />
          <div className="yt-skeleton" style={{ height: '14px', width: '92%' }} />
          <div className="yt-skeleton" style={{ height: '14px', width: '84%' }} />
          <div className="yt-skeleton" style={{ height: '120px', width: '100%', marginTop: '8px' }} />
        </div>
        <div style={{ background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: '14px', padding: '20px', display: 'flex', flexDirection: 'column', gap: '12px' }}>
          <div className="yt-skeleton" style={{ height: '18px', width: '55%' }} />
          <div className="yt-skeleton" style={{ height: '56px', width: '100%' }} />
          <div className="yt-skeleton" style={{ height: '56px', width: '100%' }} />
        </div>
      </div>
    </div>
  )
}

export function YouTubePage({ user: _user }: YouTubePageProps) {
  const [consulta, setConsulta] = useState('')
  const [loading, setLoading] = useState(false)
  const [stageIndex, setStageIndex] = useState(0)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [resultado, setResultado] = useState<AgentQueryResponse | null>(null)
  const [historial, setHistorial] = useState<HistoryEntry[]>(loadSessionHistory)
  const [traceFilter, setTraceFilter] = useState<TraceFilter>('todos')
  const [copied, setCopied] = useState(false)

  useEffect(() => {
    if (!loading) return
    const t1 = window.setTimeout(() => setStageIndex(1), 1200)
    const t2 = window.setTimeout(() => setStageIndex(2), 2600)
    const t3 = window.setTimeout(() => setStageIndex(3), 5800)
    return () => {
      window.clearTimeout(t1)
      window.clearTimeout(t2)
      window.clearTimeout(t3)
    }
  }, [loading])

  const ejecutarConsulta = async (textoConsulta: string) => {
    const limpia = textoConsulta.trim()
    if (limpia.length < 2) {
      setErrorMsg('Escribe una consulta de al menos 2 caracteres para el agente.')
      return
    }
    setConsulta(limpia)
    setStageIndex(0)
    setLoading(true)
    setErrorMsg(null)
    setCopied(false)
    try {
      const data = await queryAgent(limpia)
      setResultado(data)
      if (data.status === 'success') {
        const nextHistory: HistoryEntry[] = [
          {
            consulta: limpia,
            resultado: data,
            fecha: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
          },
          ...historial.filter((h) => h.consulta.toLowerCase() !== limpia.toLowerCase()),
        ].slice(0, MAX_HISTORY)
        setHistorial(nextHistory)
        saveSessionHistory(nextHistory)
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'No se pudo consultar al agente.'
      setErrorMsg(msg)
    } finally {
      setLoading(false)
    }
  }

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault()
    void ejecutarConsulta(consulta)
  }

  const handleLimpiar = () => {
    setConsulta('')
    setResultado(null)
    setErrorMsg(null)
    setCopied(false)
  }

  const handleCopiar = async () => {
    if (!resultado?.respuesta) return
    try {
      await navigator.clipboard.writeText(resultado.respuesta)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1800)
    } catch {
      // Ignorar si clipboard no está disponible
    }
  }

  const estadoVisual = resultado ? etiquetaEstado(resultado.status) : null
  const trazaFiltrada = (resultado?.traza || []).filter((ev) => {
    if (traceFilter === 'herramientas') return ev.tipo === 'accion' || ev.tipo === 'observacion'
    if (traceFilter === 'errores') return ev.es_error || ev.mensaje.toLowerCase().includes('replan')
    return true
  })

  return (
    <div style={{ maxWidth: '1240px', margin: '0 auto', padding: '24px 16px' }}>
      {/* Encabezado */}
      <div style={{ marginBottom: '18px' }}>
        <span
          style={{
            display: 'inline-block',
            fontSize: '11px',
            fontWeight: 700,
            letterSpacing: '0.6px',
            color: 'var(--accent)',
            background: 'var(--accent-soft)',
            padding: '4px 10px',
            borderRadius: '4px',
            textTransform: 'uppercase',
          }}
        >
          Agente IA · Tool Use + Plan-and-Execute + Paralelización
        </span>
        <h1 tabIndex={-1} style={{ margin: '8px 0 4px', fontSize: '24px', fontWeight: 800, color: 'var(--ink)' }}>
          Agente Investigador de Opiniones en YouTube
        </h1>
        <p style={{ margin: 0, fontSize: '14px', color: 'var(--muted)' }}>
          Consulta en lenguaje natural sobre un producto o compara dos opciones. El agente planifica, busca videos en español, filtra comentarios por idioma/relevancia y clasifica estrellas (1-5) usando el modelo ML de ReviewIQ.
        </p>
      </div>

      {/* Orbe de Partículas 3D (Opción 1, Modo A) sobre el buscador */}
      <AgentParticleOrb active={loading} stageLabel={ETAPAS_CARGA[stageIndex]} />

      {/* Formulario y ejemplos rápidos */}
      <div
        style={{
          background: 'var(--surface)',
          border: `1px solid ${loading ? 'rgba(28, 85, 71, 0.45)' : 'var(--line)'}`,
          borderRadius: '14px',
          padding: '20px',
          marginBottom: '24px',
          transition: 'border-color 220ms ease, box-shadow 220ms ease',
          boxShadow: loading ? '0 8px 24px rgba(28, 85, 71, 0.08)' : 'none',
        }}
      >
        <form onSubmit={handleSubmit} style={{ display: 'flex', gap: '10px', flexWrap: 'wrap', alignItems: 'center' }}>
          <div style={{ flex: '1 1 320px', position: 'relative' }}>
            <input
              type="text"
              maxLength={500}
              value={consulta}
              onChange={(e) => setConsulta(e.target.value)}
              disabled={loading}
              placeholder="Ej. ¿Qué opina la gente de Bambu Lab A1? o Compara Bambu Lab A1 vs Creality K1"
              style={{
                width: '100%',
                padding: '11px 64px 11px 14px',
                borderRadius: '8px',
                border: '1px solid var(--line)',
                background: 'var(--canvas)',
                color: 'var(--ink)',
                fontSize: '14px',
              }}
            />
            <span
              style={{
                position: 'absolute',
                right: '10px',
                top: '50%',
                transform: 'translateY(-50%)',
                fontSize: '11px',
                fontFamily: 'var(--mono)',
                color: 'var(--muted)',
              }}
            >
              {consulta.length}/500
            </span>
          </div>
          <button
            type="submit"
            disabled={loading}
            style={{
              padding: '11px 20px',
              borderRadius: '8px',
              border: 'none',
              background: loading ? 'var(--muted)' : 'var(--accent)',
              color: '#fff',
              fontWeight: 700,
              fontSize: '14px',
            }}
          >
            {loading ? 'Ejecutando...' : 'Consultar agente'}
          </button>
          {(consulta || resultado) && !loading && (
            <button
              type="button"
              className="yt-chip"
              onClick={handleLimpiar}
              style={{
                padding: '11px 14px',
                borderRadius: '8px',
                border: '1px solid var(--line)',
                background: 'var(--canvas)',
                color: 'var(--muted)',
                fontSize: '13px',
                fontWeight: 600,
              }}
            >
              Limpiar
            </button>
          )}
        </form>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '12px', alignItems: 'center' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted)', fontWeight: 600 }}>Pruebas rápidas:</span>
          {EJEMPLOS_RAPIDOS.map((ej) => (
            <button
              key={ej.etiqueta}
              type="button"
              className="yt-chip"
              disabled={loading}
              onClick={() => void ejecutarConsulta(ej.consulta)}
              style={{
                padding: '6px 10px',
                borderRadius: '999px',
                border: '1px solid var(--line)',
                background: 'var(--canvas)',
                color: 'var(--ink)',
                fontSize: '12px',
              }}
            >
              {ej.etiqueta}
            </button>
          ))}
        </div>

        {/* Historial reciente en sesión (0 tokens al reabrir) */}
        {historial.length > 0 && (
          <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '10px', alignItems: 'center', paddingTop: '10px', borderTop: '1px dashed var(--line)' }}>
            <span style={{ fontSize: '11px', color: 'var(--muted)', fontWeight: 600 }}>Recientes en sesión:</span>
            {historial.map((item) => (
              <button
                key={item.consulta}
                type="button"
                className="yt-chip"
                disabled={loading}
                onClick={() => {
                  setConsulta(item.consulta)
                  setResultado(item.resultado)
                  setErrorMsg(null)
                }}
                style={{
                  padding: '4px 10px',
                  borderRadius: '999px',
                  border: '1px solid var(--line)',
                  background: 'var(--surface)',
                  color: 'var(--ink)',
                  fontSize: '11px',
                  maxWidth: '260px',
                  overflow: 'hidden',
                  textOverflow: 'ellipsis',
                  whiteSpace: 'nowrap',
                }}
                title={item.consulta}
              >
                {item.fecha} · {item.consulta}
              </button>
            ))}
          </div>
        )}

        {errorMsg && (
          <div
            style={{
              marginTop: '14px',
              padding: '12px',
              borderRadius: '8px',
              border: '1px solid rgba(158, 54, 45, 0.3)',
              background: 'rgba(158, 54, 45, 0.08)',
              color: 'var(--error)',
              fontSize: '13px',
            }}
          >
            {errorMsg}
          </div>
        )}
      </div>

      {/* Estado vacío */}
      {!resultado && !loading && (
        <div
          style={{
            background: 'var(--surface)',
            border: '1px dashed var(--line)',
            borderRadius: '14px',
            padding: '32px',
            textAlign: 'center',
            color: 'var(--muted)',
          }}
        >
          Envía una consulta o selecciona una prueba rápida arriba para observar el plan, las métricas del modelo ML y la traza de ejecución.
        </div>
      )}

      {/* Estado de carga con stepper y skeleton */}
      {loading && <LoadingSkeletonGrid stageIndex={stageIndex} />}

      {/* Resultados en 2 columnas */}
      {resultado && !loading && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '20px', alignItems: 'start' }}>
          {/* COLUMNA IZQUIERDA: Síntesis y Métricas */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
            {/* Respuesta del Agente */}
            <div
              className="yt-card-enter"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--line)',
                borderRadius: '14px',
                padding: '20px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '10px', flexWrap: 'wrap', marginBottom: '12px' }}>
                {estadoVisual && (
                  <span
                    style={{
                      fontSize: '11px',
                      fontWeight: 700,
                      padding: '4px 10px',
                      borderRadius: '999px',
                      background: estadoVisual.bg,
                      color: estadoVisual.color,
                      border: `1px solid ${estadoVisual.border}`,
                    }}
                  >
                    {estadoVisual.texto}
                  </span>
                )}
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span style={{ fontSize: '12px', color: 'var(--muted)', fontFamily: 'var(--mono)' }}>
                    flujo: {resultado.tipo_flujo}
                  </span>
                  <button
                    type="button"
                    className="yt-chip"
                    onClick={() => void handleCopiar()}
                    style={{
                      padding: '4px 10px',
                      borderRadius: '6px',
                      border: '1px solid var(--line)',
                      background: 'var(--canvas)',
                      color: 'var(--ink)',
                      fontSize: '11px',
                    }}
                  >
                    {copied ? 'Copiado' : 'Copiar'}
                  </button>
                </div>
              </div>

              <h2 style={{ margin: '0 0 10px', fontSize: '17px', fontWeight: 700, color: 'var(--ink)' }}>
                Respuesta del Agente
              </h2>
              <div style={{ whiteSpace: 'pre-wrap', color: 'var(--ink)', fontSize: '14px', lineHeight: 1.65 }}>
                {resultado.respuesta}
              </div>
            </div>

            {/* Comparativa directa con barra de duelo visual */}
            {resultado.comparativa && (
              <div
                className="yt-card-enter"
                style={{
                  background: 'var(--surface)',
                  border: '1px solid rgba(28, 85, 71, 0.3)',
                  borderRadius: '14px',
                  padding: '20px',
                }}
              >
                <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--accent)', textTransform: 'uppercase', marginBottom: '6px' }}>
                  Comparativa directa (Agregador determinista)
                </div>
                <div style={{ fontSize: '17px', fontWeight: 800, color: 'var(--ink)', marginBottom: '12px' }}>
                  Mejor promedio: {resultado.comparativa.ganador_estrellas} (diferencia de {resultado.comparativa.diferencia_estrellas.toFixed(2)} estrellas)
                </div>

                {/* Barra de duelo de opiniones positivas */}
                <div style={{ marginBottom: '14px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', color: 'var(--muted)', marginBottom: '4px' }}>
                    <span>{resultado.comparativa.producto_a} ({resultado.comparativa.positivas_a_pct}% pos.)</span>
                    <span>{resultado.comparativa.producto_b} ({resultado.comparativa.positivas_b_pct}% pos.)</span>
                  </div>
                  <div style={{ display: 'flex', height: '10px', borderRadius: '999px', overflow: 'hidden', border: '1px solid var(--line)', background: 'var(--canvas)' }}>
                    {(() => {
                      const sumPos = resultado.comparativa.positivas_a_pct + resultado.comparativa.positivas_b_pct
                      const pctA = sumPos > 0 ? (resultado.comparativa.positivas_a_pct / sumPos) * 100 : 50
                      return (
                        <>
                          <div className="yt-bar-fill" style={{ width: `${pctA}%`, background: 'var(--accent)' }} />
                          <div className="yt-bar-fill" style={{ width: `${100 - pctA}%`, background: 'var(--gold)' }} />
                        </>
                      )
                    })()}
                  </div>
                </div>

                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '12px' }}>
                  <div style={{ padding: '12px', borderRadius: '8px', background: 'var(--canvas)', border: '1px solid var(--line)' }}>
                    <div style={{ fontWeight: 700, color: 'var(--ink)' }}>{resultado.comparativa.producto_a}</div>
                    <div style={{ fontSize: '18px', fontWeight: 800, color: 'var(--accent)' }}>{resultado.comparativa.promedio_a.toFixed(2)} / 5</div>
                    <div style={{ fontSize: '12px', color: 'var(--muted)' }}>
                      Positivas: {resultado.comparativa.positivas_a_pct}% · Críticas: {resultado.comparativa.criticas_a_pct}%
                    </div>
                  </div>
                  <div style={{ padding: '12px', borderRadius: '8px', background: 'var(--canvas)', border: '1px solid var(--line)' }}>
                    <div style={{ fontWeight: 700, color: 'var(--ink)' }}>{resultado.comparativa.producto_b}</div>
                    <div style={{ fontSize: '18px', fontWeight: 800, color: 'var(--gold)' }}>{resultado.comparativa.promedio_b.toFixed(2)} / 5</div>
                    <div style={{ fontSize: '12px', color: 'var(--muted)' }}>
                      Positivas: {resultado.comparativa.positivas_b_pct}% · Críticas: {resultado.comparativa.criticas_b_pct}%
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Tarjetas por producto */}
            {resultado.metricas_productos.map((metrica) => (
              <ProductMetricsCard key={metrica.producto} metrica={metrica} />
            ))}
          </div>

          {/* COLUMNA DERECHA: Observabilidad (Paralelización, Plan, Traza) */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
            {/* Métricas de Paralelización y Uso LLM */}
            <div
              className="yt-card-enter"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--line)',
                borderRadius: '14px',
                padding: '18px',
              }}
            >
              <h3 style={{ margin: '0 0 12px', fontSize: '15px', fontWeight: 700, color: 'var(--ink)' }}>
                Observabilidad: Paralelización y Consumo LLM
              </h3>

              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '10px', marginBottom: '12px' }}>
                <div style={{ padding: '10px', borderRadius: '8px', background: 'var(--canvas)', border: '1px solid var(--line)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--muted)' }}>Llamadas LLM</div>
                  <div style={{ fontSize: '16px', fontWeight: 700, fontFamily: 'var(--mono)' }}>{resultado.uso_llm.llamadas}</div>
                </div>
                <div style={{ padding: '10px', borderRadius: '8px', background: 'var(--canvas)', border: '1px solid var(--line)' }}>
                  <div style={{ fontSize: '11px', color: 'var(--muted)' }}>Tokens (entrada / salida)</div>
                  <div style={{ fontSize: '14px', fontWeight: 700, fontFamily: 'var(--mono)' }}>
                    {resultado.uso_llm.tokens_entrada} / {resultado.uso_llm.tokens_salida}
                  </div>
                </div>
              </div>

              {resultado.paralelizacion && (
                <div
                  style={{
                    padding: '12px',
                    borderRadius: '8px',
                    background: 'var(--accent-soft)',
                    border: '1px solid rgba(28, 85, 71, 0.2)',
                    fontSize: '12px',
                    color: 'var(--ink)',
                  }}
                >
                  <div>
                    <strong>Hilos paralelos:</strong> {resultado.paralelizacion.hilos}
                  </div>
                  <div>
                    <strong>Tiempo real de reloj:</strong> {resultado.paralelizacion.tiempo_reloj_ms.toFixed(0)} ms
                    {' · '}
                    <strong>Secuencial estimado:</strong> {resultado.paralelizacion.tiempo_secuencial_estimado_ms.toFixed(0)} ms
                  </div>
                  <div style={{ color: 'var(--accent)', fontWeight: 700, marginTop: '2px' }}>
                    Tiempo ahorrado: {resultado.paralelizacion.tiempo_ahorrado_ms.toFixed(0)} ms
                  </div>
                </div>
              )}
            </div>

            {/* Plan-and-Execute */}
            <div
              className="yt-card-enter"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--line)',
                borderRadius: '14px',
                padding: '18px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '12px' }}>
                <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 700, color: 'var(--ink)' }}>
                  Plan-and-Execute
                </h3>
                <span style={{ fontSize: '11px', fontFamily: 'var(--mono)', color: 'var(--muted)' }}>
                  Replanificaciones: {resultado.replanificaciones}
                </span>
              </div>

              {resultado.plan.length === 0 ? (
                <div style={{ fontSize: '12px', color: 'var(--muted)' }}>
                  No se generó plan de herramientas porque la consulta se resolvió en la evaluación previa.
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
                  {resultado.plan.map((paso) => (
                    <div
                      key={paso.numero}
                      style={{
                        padding: '10px 12px',
                        borderRadius: '8px',
                        border: '1px solid var(--line)',
                        background: 'var(--canvas)',
                        fontSize: '12px',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', gap: '8px', marginBottom: '2px' }}>
                        <strong style={{ color: 'var(--ink)' }}>Paso {paso.numero}</strong>
                        <span
                          style={{
                            fontSize: '10px',
                            fontWeight: 700,
                            textTransform: 'uppercase',
                            color:
                              paso.estado === 'completado'
                                ? 'var(--accent)'
                                : paso.estado === 'fallido'
                                  ? 'var(--error)'
                                  : 'var(--gold)',
                          }}
                        >
                          {paso.estado}
                        </span>
                      </div>
                      <div style={{ color: 'var(--ink)' }}>{paso.descripcion}</div>
                      {paso.resultado && (
                        <div style={{ marginTop: '4px', fontSize: '11px', color: 'var(--muted)' }}>{paso.resultado}</div>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Registro Cronológico (Traza filtrable) */}
            <div
              className="yt-card-enter"
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--line)',
                borderRadius: '14px',
                padding: '18px',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
                <h3 style={{ margin: 0, fontSize: '15px', fontWeight: 700, color: 'var(--ink)' }}>
                  Traza de Ejecución ({trazaFiltrada.length}/{resultado.traza.length})
                </h3>
                <div style={{ display: 'flex', gap: '6px' }}>
                  {(
                    [
                      { id: 'todos', label: 'Todos' },
                      { id: 'herramientas', label: 'Herramientas' },
                      { id: 'errores', label: 'Errores / Replanes' },
                    ] as const
                  ).map((f) => {
                    const selected = traceFilter === f.id
                    return (
                      <button
                        key={f.id}
                        type="button"
                        className="yt-chip"
                        onClick={() => setTraceFilter(f.id)}
                        style={{
                          padding: '3px 8px',
                          borderRadius: '999px',
                          border: `1px solid ${selected ? 'var(--accent)' : 'var(--line)'}`,
                          background: selected ? 'var(--accent-soft)' : 'var(--canvas)',
                          color: selected ? 'var(--accent)' : 'var(--muted)',
                          fontSize: '11px',
                          fontWeight: selected ? 700 : 500,
                        }}
                      >
                        {f.label}
                      </button>
                    )
                  })}
                </div>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '420px', overflowY: 'auto' }}>
                {trazaFiltrada.length === 0 ? (
                  <div style={{ padding: '12px', fontSize: '12px', color: 'var(--muted)', textAlign: 'center', background: 'var(--canvas)', borderRadius: '8px' }}>
                    Sin eventos para el filtro seleccionado.
                  </div>
                ) : (
                  trazaFiltrada.map((ev) => <TraceEventRow key={ev.indice} ev={ev} />)
                )}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
