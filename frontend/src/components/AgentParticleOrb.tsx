import { useEffect, useRef } from 'react'

interface AgentParticleOrbProps {
  active: boolean
  stageLabel: string
}

interface SpherePoint {
  bx: number
  by: number
  bz: number
  phase: number
  color: string
}

const PALETTE = ['#1c5547', '#1c5547', '#2f8c73', '#2f8c73', '#906019']

function buildFibonacciSphere(count: number): SpherePoint[] {
  const points: SpherePoint[] = []
  const goldenAngle = Math.PI * (3 - Math.sqrt(5))
  for (let i = 0; i < count; i += 1) {
    const y = 1 - (i / (count - 1)) * 2
    const radius = Math.sqrt(Math.max(0, 1 - y * y))
    const theta = goldenAngle * i
    points.push({
      bx: Math.cos(theta) * radius,
      by: y,
      bz: Math.sin(theta) * radius,
      phase: i * 0.17,
      color: PALETTE[i % PALETTE.length],
    })
  }
  return points
}

export function AgentParticleOrb({ active, stageLabel }: AgentParticleOrbProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const pointsRef = useRef<SpherePoint[]>(buildFibonacciSphere(150))
  const activeRef = useRef(active)
  const blendRef = useRef(active ? 1 : 0)

  useEffect(() => {
    activeRef.current = active
  }, [active])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const width = 160
    const height = 104
    canvas.width = width * dpr
    canvas.height = height * dpr
    canvas.style.width = `${width}px`
    canvas.style.height = `${height}px`
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    let rafId = 0
    let angle = 0
    let last = performance.now()

    const render = (now: number) => {
      const dt = Math.min(0.05, (now - last) * 0.001)
      last = now

      // Transición suave entre estado reposo (0) y estado activo consultando (1)
      const target = activeRef.current ? 1 : 0
      blendRef.current += (target - blendRef.current) * Math.min(1, dt * 5)
      const b = blendRef.current

      const t = reducedMotion ? 0 : now * 0.001
      const speed = 0.28 + b * 0.85
      if (!reducedMotion) {
        angle += dt * speed
      }

      ctx.clearRect(0, 0, width, height)

      const rotX = Math.sin(t * (0.35 + b * 0.3)) * (0.18 + b * 0.18)
      const cosY = Math.cos(angle)
      const sinY = Math.sin(angle)
      const cosX = Math.cos(rotX)
      const sinX = Math.sin(rotX)

      const projected: { x: number; y: number; z: number; r: number; a: number; c: string }[] = []
      const baseRadius = 33 + b * 6

      for (const p of pointsRef.current) {
        // En reposo: esfera estable con micro-respiración; activa: ondas orgánicas marcadas
        const waveAmp = 0.025 + b * 0.165
        const waveFreq = 1.6 + b * 1.8
        const wave = 1 + waveAmp * Math.sin(t * waveFreq + p.phase) * Math.cos(t * 1.5 + p.by * 2.5)
        const px = p.bx * wave
        const py = p.by * wave
        const pz = p.bz * wave

        const x1 = px * cosY - pz * sinY
        const z1 = px * sinY + pz * cosY
        const y2 = py * cosX - z1 * sinX
        const z2 = py * sinX + z1 * cosX

        const depth = 2.6 / (2.6 - z2 * 0.65)
        const sx = width / 2 + x1 * baseRadius * depth
        const sy = height / 2 + y2 * baseRadius * depth
        const alpha = Math.max(0.16, Math.min(0.95, (z2 + 1.2) * (0.34 + b * 0.12)))
        const radius = Math.max(1.1, (z2 + 1.45) * (1.2 + b * 0.3))

        projected.push({ x: sx, y: sy, z: z2, r: radius, a: alpha, c: p.color })
      }

      projected.sort((a, bPt) => a.z - bPt.z)
      for (const pt of projected) {
        ctx.globalAlpha = pt.a
        ctx.fillStyle = pt.c
        ctx.beginPath()
        ctx.arc(pt.x, pt.y, pt.r, 0, Math.PI * 2)
        ctx.fill()
      }
      ctx.globalAlpha = 1

      if (!reducedMotion) {
        rafId = window.requestAnimationFrame(render)
      }
    }

    rafId = window.requestAnimationFrame(render)
    return () => {
      if (rafId) window.cancelAnimationFrame(rafId)
    }
  }, [])

  return (
    <div className={`yt-orb-stage${active ? ' yt-orb-stage--active' : ''}`}>
      <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: '4px' }}>
        <canvas ref={canvasRef} />
        <div
          style={{
            display: 'inline-flex',
            alignItems: 'center',
            gap: '8px',
            padding: '4px 12px',
            borderRadius: '999px',
            background: active ? 'var(--accent-soft)' : 'transparent',
            border: `1px solid ${active ? 'rgba(28, 85, 71, 0.22)' : 'transparent'}`,
            fontSize: '12px',
            fontWeight: active ? 600 : 500,
            color: active ? 'var(--accent)' : 'var(--muted)',
            transition: 'all 220ms ease',
          }}
        >
          {active && <span className="yt-pulse-dot" />}
          <span>{active ? stageLabel : 'Agente listo para investigar'}</span>
        </div>
      </div>
    </div>
  )
}
