import { useState } from 'react'
import { queryAgent } from '../api/agentApi'
import type {
  AgentProductMetrics,
  AgentQueryResponse,
  AgentStatus,
  AgentTraceEvent,
} from '../api/agentApi'
import type { UserSession } from '../types/reviewHome'

interface YouTubePageProps {
  user?: UserSession | null
}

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

function ProductMetricsCard({ metrica }: { metrica: AgentProductMetrics }) {
  const total = metrica.total_comentarios || 1
  const niveles = ['5', '4', '3', '2', '1']

  return (
    <div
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
            {metrica.total_comentarios} comentarios en español clasificados
            {metrica.descartados_idioma > 0 ? ` · ${metrica.descartados_idioma} descartados por idioma` : ''}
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
            Promedio real ML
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

      {/* Muestra de comentarios clasificados */}
      {metrica.comentarios_clasificados.length > 0 && (
        <div>
          <div style={{ fontSize: '11px', fontWeight: 700, color: 'var(--muted)', textTransform: 'uppercase', marginBottom: '8px' }}>
            Muestra clasificada ({metrica.comentarios_clasificados.length})
          </div>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '260px', overflowY: 'auto' }}>
            {metrica.comentarios_clasificados.slice(0, 8).map((c, idx) => (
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
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px', gap: '8px' }}>
                  <strong style={{ color: 'var(--ink)' }}>{c.author}</strong>
                  <span style={{ fontFamily: 'var(--mono)', fontWeight: 700, color: c.stars >= 4 ? 'var(--accent)' : c.stars === 3 ? 'var(--gold)' : 'var(--error)' }}>
                    {c.stars}/5 ({Math.round(c.confianza * 100)}%)
                  </span>
                </div>
                <div style={{ color: 'var(--ink)' }}>{c.text}</div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function TraceEventRow({ ev }: { ev: AgentTraceEvent }) {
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
        <span style={{ fontWeight: 700, color: ev.es_error ? 'var(--error)' : 'var(--accent)', textTransform: 'uppercase', fontSize: '10px' }}>
          #{ev.indice} · {ev.tipo} · {ev.etapa}
        </span>
        <span style={{ fontFamily: 'var(--mono)', fontSize: '10px', color: 'var(--muted)' }}>
          {ev.timestamp_ms.toFixed(0)} ms
        </span>
      </div>
      <div style={{ color: 'var(--ink)', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>{ev.mensaje}</div>
    </div>
  )
}

export function YouTubePage({ user: _user }: YouTubePageProps) {
  const [consulta, setConsulta] = useState('')
  const [loading, setLoading] = useState(false)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [resultado, setResultado] = useState<AgentQueryResponse | null>(null)

  const ejecutarConsulta = async (textoConsulta: string) => {
    const limpia = textoConsulta.trim()
    if (limpia.length < 2) {
      setErrorMsg('Escribe una consulta de al menos 2 caracteres para el agente.')
      return
    }
    setConsulta(limpia)
    setLoading(true)
    setErrorMsg(null)
    try {
      const data = await queryAgent(limpia)
      setResultado(data)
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

  const estadoVisual = resultado ? etiquetaEstado(resultado.status) : null

  return (
    <div style={{ maxWidth: '1240px', margin: '0 auto', padding: '24px 16px' }}>
      {/* Encabezado */}
      <div style={{ marginBottom: '20px' }}>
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
          Consulta en lenguaje natural sobre un producto o compara dos opciones. El agente planifica, busca videos en español, filtra comentarios por idioma y clasifica estrellas (1-5) usando el modelo ML de ReviewIQ.
        </p>
      </div>

      {/* Formulario y ejemplos rápidos */}
      <div
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--line)',
          borderRadius: '14px',
          padding: '20px',
          marginBottom: '24px',
        }}
      >
        <form onSubmit={handleSubmit} style={{ display: 'flex', gap: '10px', flexWrap: 'wrap' }}>
          <input
            type="text"
            value={consulta}
            onChange={(e) => setConsulta(e.target.value)}
            disabled={loading}
            placeholder="Ej. ¿Qué opina la gente de Bambu Lab A1? o Compara Bambu Lab A1 vs Creality K1"
            style={{
              flex: '1 1 320px',
              padding: '11px 14px',
              borderRadius: '8px',
              border: '1px solid var(--line)',
              background: 'var(--canvas)',
              color: 'var(--ink)',
              fontSize: '14px',
            }}
          />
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
            {loading ? 'Ejecutando agente...' : 'Consultar agente'}
          </button>
        </form>

        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap', marginTop: '12px', alignItems: 'center' }}>
          <span style={{ fontSize: '12px', color: 'var(--muted)', fontWeight: 600 }}>Pruebas rápidas:</span>
          {EJEMPLOS_RAPIDOS.map((ej) => (
            <button
              key={ej.etiqueta}
              type="button"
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

      {/* Cuerpo principal en 2 columnas */}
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

      {loading && (
        <div
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--line)',
            borderRadius: '14px',
            padding: '28px',
            textAlign: 'center',
            color: 'var(--ink)',
          }}
        >
          Ejecutando ciclo agéntico (Evaluación previa, Planificación, YouTube API v3, filtro en español y modelo ML de ReviewIQ)...
        </div>
      )}

      {resultado && !loading && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '20px', alignItems: 'start' }}>
          {/* COLUMNA IZQUIERDA: Síntesis y Métricas */}
          <div style={{ display: 'flex', flexDirection: 'column', gap: '18px' }}>
            {/* Respuesta del Agente */}
            <div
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
                <span style={{ fontSize: '12px', color: 'var(--muted)', fontFamily: 'var(--mono)' }}>
                  flujo: {resultado.tipo_flujo}
                </span>
              </div>

              <h2 style={{ margin: '0 0 10px', fontSize: '17px', fontWeight: 700, color: 'var(--ink)' }}>
                Respuesta del Agente
              </h2>
              <div style={{ whiteSpace: 'pre-wrap', color: 'var(--ink)', fontSize: '14px', lineHeight: 1.65 }}>
                {resultado.respuesta}
              </div>
            </div>

            {/* Comparativa directa si hay 2 productos */}
            {resultado.comparativa && (
              <div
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
                    <div style={{ fontSize: '18px', fontWeight: 800, color: 'var(--accent)' }}>{resultado.comparativa.promedio_b.toFixed(2)} / 5</div>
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

            {/* Registro Cronológico (Traza) */}
            <div
              style={{
                background: 'var(--surface)',
                border: '1px solid var(--line)',
                borderRadius: '14px',
                padding: '18px',
              }}
            >
              <h3 style={{ margin: '0 0 12px', fontSize: '15px', fontWeight: 700, color: 'var(--ink)' }}>
                Traza de Ejecución ({resultado.traza.length} eventos)
              </h3>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', maxHeight: '420px', overflowY: 'auto' }}>
                {resultado.traza.map((ev) => (
                  <TraceEventRow key={ev.indice} ev={ev} />
                ))}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
