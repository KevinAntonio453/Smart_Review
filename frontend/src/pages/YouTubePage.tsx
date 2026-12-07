import { useEffect, useState } from 'react'
import { fetchEntities, fetchReviews, syncYouTube } from '../api/reviewApi'
import type { Entidad, Resena, UserSession } from '../types/reviewHome'

interface YouTubePageProps {
  user?: UserSession | null
}

export function YouTubePage({ user: _user }: YouTubePageProps) {
  const [entidades, setEntidades] = useState<Entidad[]>([])
  const [entidadId, setEntidadId] = useState<string>('')
  const [videoUrl, setVideoUrl] = useState('')
  const [cantidad, setCantidad] = useState<number>(30)
  const [loadingSync, setLoadingSync] = useState(false)
  const [loadingReviews, setLoadingReviews] = useState(false)
  const [mensaje, setMensaje] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [resenasYouTube, setResenasYouTube] = useState<Resena[]>([])

  // Cargar entidades disponibles
  useEffect(() => {
    fetchEntities()
      .then((data) => {
        setEntidades(data)
        if (data.length > 0) {
          setEntidadId(data[0].id)
        }
      })
      .catch((err) => console.error('Error cargando entidades:', err))
  }, [])

  // Cargar reseñas de YouTube de la entidad seleccionada
  useEffect(() => {
    if (!entidadId) return
    setLoadingReviews(true)
    fetchReviews(entidadId, { fuente: 'youtube' })
      .then((resenas) => setResenasYouTube(resenas))
      .catch((err) => console.error('Error cargando reseñas de YouTube:', err))
      .finally(() => setLoadingReviews(false))
  }, [entidadId])

  // Extraer ID de video para vista previa
  const matchId = videoUrl.match(/(?:v=|\/|youtu\.be\/|embed\/|shorts\/)([0-9A-Za-z_-]{11})/)
  const videoId = matchId ? matchId[1] : null

  const entidadSeleccionada = entidades.find((e) => e.id === entidadId)

  // Ejecutar sincronización
  const handleSync = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!videoUrl.trim()) {
      setError('Por favor ingresa un enlace o ID de video de YouTube válido.')
      return
    }
    if (!entidadId) {
      setError('Por favor selecciona una aplicación para vincular los comentarios.')
      return
    }

    setLoadingSync(true)
    setError(null)
    setMensaje('Descargando comentarios del video y clasificándolos con Inteligencia Artificial...')

    try {
      const res = await syncYouTube({
        entidad_id: entidadId,
        video_url: videoUrl.trim(),
        cantidad: cantidad,
      })
      setMensaje(`¡Completado! Se analizaron ${res.nuevos_comentarios} comentarios nuevos con la IA.`)
      setVideoUrl('')

      // Recargar comentarios de la entidad
      const actualizadas = await fetchReviews(entidadId, { fuente: 'youtube' })
      setResenasYouTube(actualizadas)
    } catch (err: any) {
      setError(err.message || 'Ocurrió un error al procesar el video de YouTube.')
    } finally {
      setLoadingSync(false)
    }
  }

  // Helper para obtener estrellas de una reseña
  const getEstrellas = (r: Resena) => r.diagnostico?.estrellas_predichas || r.estrellas_origen || 0

  // Cálculos de métricas de YouTube
  const totalComentarios = resenasYouTube.length
  const promedioEstrellas =
    totalComentarios > 0
      ? (resenasYouTube.reduce((acc, r) => acc + getEstrellas(r), 0) / totalComentarios).toFixed(1)
      : '0.0'

  return (
    <div style={{ maxWidth: '1200px', margin: '0 auto', padding: '24px 16px' }}>
      {/* Encabezado Principal */}
      <div style={{ marginBottom: '28px' }}>
        <span
          style={{
            fontSize: '11px',
            fontWeight: 700,
            letterSpacing: '0.6px',
            color: '#dc2626',
            background: 'rgba(220, 38, 38, 0.1)',
            padding: '4px 10px',
            borderRadius: '4px',
            textTransform: 'uppercase',
          }}
        >
          ANÁLISIS MULTIPLATAFORMA
        </span>
        <h1 style={{ margin: '8px 0 4px', fontSize: '24px', fontWeight: 800, color: 'var(--ink)' }}>
          Análisis de Opiniones de YouTube
        </h1>
        <p style={{ margin: 0, fontSize: '14px', color: 'var(--muted)' }}>
          Extrae comentarios de reseñas, pruebas o críticas en video y diagnostica la reputación de la app con la Inteligencia Artificial de ReviewIQ.
        </p>
      </div>

      {/* Grid de dos columnas: Panel de Extracción y Resultados */}
      <div style={{ display: 'grid', gridTemplateColumns: '1fr 1.3fr', gap: '24px', alignItems: 'start' }}>
        {/* COLUMNA 1: Formulario de Extracción */}
        <div
          style={{
            background: 'var(--surface)',
            border: '1px solid var(--line)',
            borderRadius: '14px',
            padding: '24px',
            boxShadow: '0 4px 12px rgba(0,0,0,0.03)',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '10px', marginBottom: '18px' }}>
            <div
              style={{
                width: '36px',
                height: '36px',
                borderRadius: '8px',
                background: 'rgba(220, 38, 38, 0.12)',
                color: '#dc2626',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontSize: '16px',
                fontWeight: 'bold',
              }}
            >
              ▶
            </div>
            <div>
              <h2 style={{ margin: 0, fontSize: '16px', fontWeight: 700, color: 'var(--ink)' }}>
                Extraer Comentarios de un Video
              </h2>
              <span style={{ fontSize: '12px', color: 'var(--muted)' }}>Sincronización en vivo con YouTube</span>
            </div>
          </div>

          {error && (
            <div
              style={{
                marginBottom: '16px',
                padding: '12px',
                background: 'rgba(220, 38, 38, 0.08)',
                border: '1px solid rgba(220, 38, 38, 0.25)',
                borderRadius: '8px',
                color: '#dc2626',
                fontSize: '13px',
              }}
            >
              {error}
            </div>
          )}

          {mensaje && (
            <div
              style={{
                marginBottom: '16px',
                padding: '12px',
                background: 'rgba(16, 185, 129, 0.1)',
                border: '1px solid rgba(16, 185, 129, 0.3)',
                borderRadius: '8px',
                color: '#059669',
                fontSize: '13px',
                fontWeight: 500,
              }}
            >
              {mensaje}
            </div>
          )}

          <form onSubmit={handleSync} style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {/* Selector de App */}
            <div>
              <label
                style={{
                  display: 'block',
                  fontSize: '11px',
                  fontWeight: 700,
                  color: 'var(--muted)',
                  textTransform: 'uppercase',
                  marginBottom: '6px',
                }}
              >
                1. Selecciona la Aplicación vinculada
              </label>
              <select
                value={entidadId}
                onChange={(e) => setEntidadId(e.target.value)}
                disabled={loadingSync}
                style={{
                  width: '100%',
                  background: 'var(--bg)',
                  border: '1px solid var(--line)',
                  borderRadius: '8px',
                  padding: '10px 12px',
                  color: 'var(--ink)',
                  fontSize: '13px',
                  cursor: 'pointer',
                }}
              >
                {entidades.map((ent) => (
                  <option key={ent.id} value={ent.id}>
                    {ent.nombre} ({ent.categoria})
                  </option>
                ))}
              </select>
            </div>

            {/* Input URL */}
            <div>
              <label
                style={{
                  display: 'block',
                  fontSize: '11px',
                  fontWeight: 700,
                  color: 'var(--muted)',
                  textTransform: 'uppercase',
                  marginBottom: '6px',
                }}
              >
                2. Enlace del Video de YouTube
              </label>
              <input
                type="text"
                placeholder="https://www.youtube.com/watch?v=... o youtu.be/..."
                value={videoUrl}
                onChange={(e) => setVideoUrl(e.target.value)}
                disabled={loadingSync}
                style={{
                  width: '100%',
                  boxSizing: 'border-box',
                  background: 'var(--bg)',
                  border: '1px solid var(--line)',
                  borderRadius: '8px',
                  padding: '10px 12px',
                  color: 'var(--ink)',
                  fontSize: '13px',
                  outline: 'none',
                }}
              />
            </div>

            {/* Vista previa miniatura */}
            {videoId && (
              <div
                style={{
                  position: 'relative',
                  borderRadius: '8px',
                  overflow: 'hidden',
                  border: '1px solid var(--line)',
                  background: '#000',
                }}
              >
                <img
                  src={`https://img.youtube.com/vi/${videoId}/hqdefault.jpg`}
                  alt="Vista previa del video"
                  style={{ width: '100%', height: '150px', objectFit: 'cover', opacity: 0.9 }}
                />
                <div
                  style={{
                    position: 'absolute',
                    bottom: '8px',
                    left: '10px',
                    fontSize: '11px',
                    color: '#ffffff',
                    background: 'rgba(220, 38, 38, 0.9)',
                    padding: '3px 8px',
                    borderRadius: '4px',
                    fontWeight: 600,
                  }}
                >
                  ▶ Video detectado ({videoId})
                </div>
              </div>
            )}

            {/* Slider de cantidad */}
            <div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                <label style={{ fontSize: '11px', fontWeight: 700, color: 'var(--muted)', textTransform: 'uppercase' }}>
                  3. Límite de comentarios a extraer
                </label>
                <span style={{ fontSize: '12px', fontWeight: 700, color: '#dc2626' }}>
                  {cantidad} comentarios
                </span>
              </div>
              <input
                type="range"
                min={10}
                max={100}
                step={10}
                value={cantidad}
                onChange={(e) => setCantidad(Number(e.target.value))}
                disabled={loadingSync}
                style={{ width: '100%', accentColor: '#dc2626', cursor: 'pointer' }}
              />
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', color: 'var(--muted)', marginTop: '4px' }}>
                <span>10 rápidos</span>
                <span>30 equilibrado</span>
                <span>100 profundo</span>
              </div>
            </div>

            {/* Cuadro explicativo */}
            <div
              style={{
                padding: '12px',
                background: 'rgba(220, 38, 38, 0.04)',
                border: '1px solid rgba(220, 38, 38, 0.15)',
                borderRadius: '8px',
                fontSize: '12px',
                color: 'var(--ink)',
                lineHeight: '1.5',
              }}
            >
              <strong>¿Cómo funciona?</strong> En YouTube la gente no califica con estrellas numéricas. Nuestro modelo NLP procesa el texto, detecta si es elogio o queja y le asigna la calificación estimada (1 a 5 estrellas).
            </div>

            {/* Botón de acción */}
            <button
              type="submit"
              disabled={loadingSync || !videoUrl.trim()}
              style={{
                padding: '12px 20px',
                fontSize: '14px',
                fontWeight: 600,
                borderRadius: '8px',
                background: '#dc2626',
                color: '#ffffff',
                border: 'none',
                cursor: loadingSync || !videoUrl.trim() ? 'not-allowed' : 'pointer',
                opacity: loadingSync || !videoUrl.trim() ? 0.6 : 1,
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: '8px',
              }}
            >
              {loadingSync ? 'Extrayendo y clasificando con IA...' : '▶ Iniciar Análisis con IA'}
            </button>
          </form>
        </div>

        {/* COLUMNA 2: Resultados y Diagnóstico de YouTube */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '20px' }}>
          {/* Tarjeta de métricas de YouTube */}
          <div
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--line)',
              borderRadius: '14px',
              padding: '20px 24px',
              boxShadow: '0 4px 12px rgba(0,0,0,0.03)',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '14px' }}>
              <div>
                <span style={{ fontSize: '12px', color: 'var(--muted)' }}>Opiniones analizadas de</span>
                <h3 style={{ margin: 0, fontSize: '18px', fontWeight: 700, color: 'var(--ink)' }}>
                  {entidadSeleccionada ? entidadSeleccionada.nombre : 'Aplicación'}
                </h3>
              </div>
              <div style={{ textAlign: 'right' }}>
                <span style={{ fontSize: '26px', fontWeight: 800, color: 'var(--gold)' }}>
                  {promedioEstrellas} ★
                </span>
                <span style={{ display: 'block', fontSize: '11px', color: 'var(--muted)' }}>
                  Promedio en YouTube
                </span>
              </div>
            </div>

            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
                padding: '10px 14px',
                background: 'var(--bg)',
                borderRadius: '8px',
                fontSize: '13px',
              }}
            >
              <span>Total comentarios analizados con IA:</span>
              <strong style={{ color: 'var(--ink)' }}>{totalComentarios} opiniones</strong>
            </div>
          </div>

          {/* Listado de comentarios */}
          <div
            style={{
              background: 'var(--surface)',
              border: '1px solid var(--line)',
              borderRadius: '14px',
              padding: '20px 24px',
              boxShadow: '0 4px 12px rgba(0,0,0,0.03)',
            }}
          >
            <h4 style={{ margin: '0 0 16px', fontSize: '15px', fontWeight: 700, color: 'var(--ink)' }}>
              Comentarios Clasificados por la IA ({resenasYouTube.length})
            </h4>

            {loadingReviews ? (
              <p style={{ fontSize: '13px', color: 'var(--muted)', textAlign: 'center', padding: '20px' }}>
                Cargando comentarios...
              </p>
            ) : resenasYouTube.length === 0 ? (
              <div style={{ textAlign: 'center', padding: '36px 16px', color: 'var(--muted)' }}>
                <p style={{ fontSize: '14px', margin: '0 0 6px' }}>No hay comentarios de YouTube registrados para esta app.</p>
                <span style={{ fontSize: '12px' }}>Pega el enlace de un video en el panel izquierdo para comenzar el análisis.</span>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', maxHeight: '500px', overflowY: 'auto' }}>
                {resenasYouTube.map((r, idx) => {
                  const estrellas = getEstrellas(r)
                  return (
                    <div
                      key={idx}
                      style={{
                        padding: '12px 14px',
                        background: 'var(--bg)',
                        border: '1px solid var(--line)',
                        borderRadius: '8px',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                        <span style={{ fontSize: '12px', fontWeight: 600, color: 'var(--ink)' }}>
                          {r.autor || 'Usuario de YouTube'}
                        </span>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                          <span style={{ fontSize: '12px', fontWeight: 700, color: 'var(--gold)' }}>
                            {'★'.repeat(estrellas)}
                          </span>
                          <span
                            style={{
                              fontSize: '10px',
                              fontWeight: 700,
                              padding: '2px 6px',
                              borderRadius: '4px',
                              background: 'rgba(220, 38, 38, 0.1)',
                              color: '#dc2626',
                            }}
                          >
                            YouTube
                          </span>
                        </div>
                      </div>
                      <p style={{ margin: 0, fontSize: '13px', color: 'var(--ink)', lineHeight: '1.4' }}>
                        {r.texto}
                      </p>
                    </div>
                  )
                })}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
