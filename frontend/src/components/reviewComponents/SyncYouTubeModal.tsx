import { useState } from 'react'
import { syncYouTube } from '../../api/reviewApi'
import type { Entidad } from '../../types/reviewHome'

interface SyncYouTubeModalProps {
  isOpen: boolean
  onClose: () => void
  onSuccess: () => void
  entidadActual?: Entidad | null
  entidades?: Entidad[]
}

export function SyncYouTubeModal({
  isOpen,
  onClose,
  onSuccess,
  entidadActual,
  entidades = [],
}: SyncYouTubeModalProps) {
  const [videoUrl, setVideoUrl] = useState('')
  const [entidadId, setEntidadId] = useState<string>(entidadActual?.id || (entidades[0]?.id ?? ''))
  const [cantidad, setCantidad] = useState<number>(30)
  const [loading, setLoading] = useState(false)
  const [progreso, setProgreso] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)

  if (!isOpen) return null

  // Extraer ID de video para vista previa de miniatura
  const matchId = videoUrl.match(/(?:v=|\/|youtu\.be\/|embed\/|shorts\/)([0-9A-Za-z_-]{11})/)
  const videoId = matchId ? matchId[1] : null

  const entidadElegida = entidadActual || entidades.find((e) => e.id === entidadId)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!videoUrl.trim()) {
      setError('Ingresa el enlace o ID del video de YouTube.')
      return
    }
    const targetId = entidadActual?.id || entidadId
    if (!targetId) {
      setError('Selecciona la aplicación o empresa que se evaluará.')
      return
    }

    setLoading(true)
    setError(null)
    setProgreso('Descargando comentarios del video y analizando con la IA de ReviewIQ...')

    try {
      const res = await syncYouTube({
        entidad_id: targetId,
        video_url: videoUrl.trim(),
        cantidad: cantidad,
      })
      setProgreso(`¡Éxito! Se analizaron ${res.nuevos_comentarios} comentarios nuevos.`)
      setTimeout(() => {
        setLoading(false)
        setProgreso(null)
        setVideoUrl('')
        onSuccess()
        onClose()
      }, 1200)
    } catch (err: any) {
      setError(err.message || 'Error al procesar el video de YouTube.')
      setLoading(false)
      setProgreso(null)
    }
  }

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(20, 26, 23, 0.65)',
        backdropFilter: 'blur(5px)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 100,
        padding: '16px',
      }}
      onClick={onClose}
    >
      <div
        style={{
          background: 'var(--surface)',
          border: '1px solid var(--line)',
          borderRadius: '14px',
          width: '100%',
          maxWidth: '560px',
          maxHeight: '90vh',
          display: 'flex',
          flexDirection: 'column',
          boxShadow: '0 25px 50px rgba(0,0,0,0.25)',
          overflowY: 'auto',
          padding: '24px 28px',
          position: 'relative',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Botón cerrar */}
        <button
          onClick={onClose}
          disabled={loading}
          style={{
            position: 'absolute',
            top: '16px',
            right: '18px',
            background: 'none',
            border: 'none',
            color: 'var(--muted)',
            fontSize: '22px',
            fontWeight: 'bold',
            cursor: 'pointer',
            lineHeight: 1,
          }}
        >
          ×
        </button>

        {/* Encabezado */}
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', marginBottom: '20px' }}>
          <div
            style={{
              width: '42px',
              height: '42px',
              borderRadius: '10px',
              background: 'rgba(220, 38, 38, 0.12)',
              color: '#dc2626',
              border: '1px solid rgba(220, 38, 38, 0.25)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              fontSize: '18px',
              fontWeight: 'bold',
            }}
          >
            ▶
          </div>
          <div>
            <h3 style={{ margin: 0, fontSize: '18px', fontWeight: 700, color: 'var(--ink)' }}>
              Analizar Opiniones de YouTube
            </h3>
            <p style={{ margin: '3px 0 0', fontSize: '12px', color: 'var(--muted)' }}>
              Extrae comentarios de reseñas, pruebas o críticas y califícalas con IA
            </p>
          </div>
        </div>

        {/* Alerta de error */}
        {error && (
          <div
            style={{
              marginBottom: '16px',
              padding: '12px 14px',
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

        {/* Progreso */}
        {progreso && (
          <div
            style={{
              marginBottom: '16px',
              padding: '12px 14px',
              background: 'rgba(16, 185, 129, 0.1)',
              border: '1px solid rgba(16, 185, 129, 0.3)',
              borderRadius: '8px',
              color: '#059669',
              fontSize: '13px',
              fontWeight: 500,
            }}
          >
            {progreso}
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
          {/* Selector de entidad si no viene prefijada */}
          {!entidadActual && entidades.length > 0 && (
            <div>
              <label
                style={{
                  display: 'block',
                  fontSize: '11px',
                  fontWeight: 700,
                  letterSpacing: '0.5px',
                  color: 'var(--muted)',
                  textTransform: 'uppercase',
                  marginBottom: '6px',
                }}
              >
                Aplicación a Evaluar
              </label>
              <select
                value={entidadId}
                onChange={(e) => setEntidadId(e.target.value)}
                disabled={loading}
                style={{
                  width: '100%',
                  background: 'var(--bg)',
                  border: '1px solid var(--line)',
                  borderRadius: '8px',
                  padding: '10px 12px',
                  color: 'var(--ink)',
                  fontSize: '13px',
                }}
              >
                {entidades.map((ent) => (
                  <option key={ent.id} value={ent.id}>
                    {ent.nombre} ({ent.categoria})
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Entidad seleccionada */}
          {entidadElegida && (
            <div
              style={{
                padding: '10px 14px',
                background: 'var(--bg)',
                border: '1px solid var(--line)',
                borderRadius: '8px',
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
              }}
            >
              {entidadElegida.icono_url ? (
                <img
                  src={entidadElegida.icono_url}
                  alt={entidadElegida.nombre}
                  style={{ width: '30px', height: '30px', borderRadius: '6px', objectFit: 'cover' }}
                />
              ) : (
                <span style={{ fontSize: '18px' }}></span>
              )}
              <div style={{ fontSize: '12px' }}>
                <span style={{ color: 'var(--muted)' }}>Vinculando opiniones a:</span>{' '}
                <strong style={{ color: 'var(--ink)' }}>{entidadElegida.nombre}</strong>
              </div>
            </div>
          )}

          {/* Input de URL de YouTube */}
          <div>
            <label
              style={{
                display: 'block',
                fontSize: '11px',
                fontWeight: 700,
                letterSpacing: '0.5px',
                color: 'var(--muted)',
                textTransform: 'uppercase',
                marginBottom: '6px',
              }}
            >
              Enlace o ID del Video de YouTube
            </label>
            <input
              type="text"
              placeholder="https://www.youtube.com/watch?v=... o youtu.be/..."
              value={videoUrl}
              onChange={(e) => setVideoUrl(e.target.value)}
              disabled={loading}
              style={{
                width: '100%',
                boxSizing: 'border-box',
                background: 'var(--bg)',
                border: '1px solid var(--line)',
                borderRadius: '8px',
                padding: '10px 14px',
                color: 'var(--ink)',
                fontSize: '13px',
                outline: 'none',
              }}
            />
          </div>

          {/* Vista previa de miniatura */}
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
                style={{ width: '100%', height: '140px', objectFit: 'cover', opacity: 0.85 }}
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
              <label
                style={{
                  fontSize: '11px',
                  fontWeight: 700,
                  letterSpacing: '0.5px',
                  color: 'var(--muted)',
                  textTransform: 'uppercase',
                }}
              >
                Límite de Comentarios a Procesar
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
              disabled={loading}
              style={{ width: '100%', accentColor: '#dc2626', cursor: 'pointer' }}
            />
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '11px', color: 'var(--muted)', marginTop: '4px' }}>
              <span>10 rápidos</span>
              <span>30 balanceado</span>
              <span>100 profundo</span>
            </div>
          </div>

          {/* Mensaje explicativo */}
          <div
            style={{
              padding: '12px 14px',
              background: 'rgba(220, 38, 38, 0.05)',
              border: '1px solid rgba(220, 38, 38, 0.15)',
              borderRadius: '8px',
              fontSize: '12px',
              color: 'var(--ink)',
              lineHeight: '1.5',
            }}
          >
            <strong>¿Cómo funciona?</strong> En YouTube los usuarios no eligen estrellas. La IA de ReviewIQ
            analiza el texto de cada comentario, predice su calificación (1–5★), detecta elogios o quejas en las 5 dimensiones
            y recalcula el Semáforo de la app.
          </div>

          {/* Botones de acción */}
          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '10px', paddingTop: '4px' }}>
            <button
              type="button"
              onClick={onClose}
              disabled={loading}
              style={{
                padding: '8px 16px',
                fontSize: '13px',
                background: 'none',
                border: '1px solid var(--line)',
                borderRadius: '6px',
                color: 'var(--muted)',
                cursor: 'pointer',
              }}
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={loading || !videoUrl.trim()}
              style={{
                padding: '9px 20px',
                fontSize: '13px',
                fontWeight: 600,
                borderRadius: '6px',
                background: '#dc2626',
                color: '#ffffff',
                border: 'none',
                cursor: loading || !videoUrl.trim() ? 'not-allowed' : 'pointer',
                opacity: loading || !videoUrl.trim() ? 0.6 : 1,
              }}
            >
              {loading ? 'Procesando con IA...' : 'Iniciar Análisis'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
