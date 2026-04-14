import { useEffect, useRef } from "react"
import * as THREE from "three"
import { EffectComposer } from "three/examples/jsm/postprocessing/EffectComposer.js"
import { RenderPass } from "three/examples/jsm/postprocessing/RenderPass.js"
import { UnrealBloomPass } from "three/examples/jsm/postprocessing/UnrealBloomPass.js"

/* ═══════════════════════════════════════════════════════
   JARVIS PARTICLES — Voice-Reactive Particle System
   Adapted from HackerParticles for Jarvis AI Assistant

   voiceState: "idle" | "listening" | "speaking" | "sleeping"
   - idle:      gentle orbit, normal scale
   - listening: particles CONTRACT inward (user speaking)
   - speaking:  particles EXPAND outward (Jarvis responding)
   - sleeping:  particles dim and drift slowly
═══════════════════════════════════════════════════════ */

const PARTICLE_COUNT = 18000

// ── SPHERE GENERATOR ──
function generateSphere(count) {
  const pts = []
  for (let i = 0; i < count; i++) {
    const phi = Math.acos(2 * Math.random() - 1)
    const theta = Math.random() * Math.PI * 2
    const r = 2 + Math.random() * 0.4
    pts.push(new THREE.Vector3(
      r * Math.sin(phi) * Math.cos(theta),
      r * Math.sin(phi) * Math.sin(theta),
      r * Math.cos(phi)
    ))
  }
  return pts
}

// ── MATRIX RAIN BACKGROUND ──
function MatrixRain({ opacity = 0.12 }) {
  const ref = useRef(null)
  useEffect(() => {
    const c = ref.current, ctx = c.getContext("2d")
    let id
    const resize = () => { c.width = window.innerWidth; c.height = window.innerHeight }
    resize()
    window.addEventListener("resize", resize)
    const CH = "アイウエオカキクケコ01ABCDEF<>{}|+-=$#@!%^&*JARVIS"
    const fs = 13
    let drops = Array(Math.floor(c.width / fs)).fill(0).map(() => Math.random() * -80)
    const reinit = () => { drops = Array(Math.floor(c.width / fs)).fill(0).map(() => Math.random() * -80) }
    window.addEventListener("resize", reinit)
    const draw = () => {
      ctx.fillStyle = "rgba(0,0,5,0.05)"
      ctx.fillRect(0, 0, c.width, c.height)
      const cols = Math.floor(c.width / fs)
      for (let i = 0; i < Math.min(cols, drops.length); i++) {
        ctx.fillStyle = Math.random() > 0.97 ? "#aaccff" : "rgba(37,99,235,0.7)"
        ctx.font = `bold ${fs}px monospace`
        ctx.fillText(CH[Math.floor(Math.random() * CH.length)], i * fs, drops[i] * fs)
        if (drops[i] * fs > c.height && Math.random() > 0.975) drops[i] = 0
        drops[i] += 0.5
      }
      id = requestAnimationFrame(draw)
    }
    draw()
    return () => {
      cancelAnimationFrame(id)
      window.removeEventListener("resize", resize)
      window.removeEventListener("resize", reinit)
    }
  }, [])
  return <canvas ref={ref} style={{ position: "absolute", inset: 0, zIndex: 0, pointerEvents: "none", opacity }} />
}

// ── SCANLINE OVERLAY ──
function Scanlines() {
  return (
    <div style={{
      position: "absolute", inset: 0, zIndex: 3, pointerEvents: "none",
      background: "repeating-linear-gradient(0deg, transparent, transparent 2px, rgba(0,0,0,0.06) 2px, rgba(0,0,0,0.06) 4px)",
      mixBlendMode: "multiply",
    }} />
  )
}

// ══════════════════════════════════════════════════════════════════════════════
//  MAIN COMPONENT
// ══════════════════════════════════════════════════════════════════════════════
export default function JarvisParticles({ voiceState = "idle" }) {
  const mountRef = useRef(null)
  const sceneRef = useRef({})
  const voiceStateRef = useRef(voiceState)

  useEffect(() => { voiceStateRef.current = voiceState }, [voiceState])

  // ── THREE.JS SETUP ──
  useEffect(() => {
    const el = mountRef.current
    if (!el) return
    const W = el.clientWidth, H = el.clientHeight

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setSize(W, H)
    renderer.setPixelRatio(Math.min(devicePixelRatio, 1.6))
    el.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(60, W / H, 0.1, 100)
    camera.position.set(0, 0, 7)

    // ── PARTICLE SYSTEM ──
    const N = PARTICLE_COUNT
    const geo = new THREE.BufferGeometry()
    const positions = new Float32Array(N * 3)
    const colors = new Float32Array(N * 3)
    const sizes = new Float32Array(N)
    const targets = new Float32Array(N * 3)
    const velocities = new Float32Array(N * 3)
    const phases = new Float32Array(N)

    for (let i = 0; i < N; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 6
      positions[i * 3 + 1] = (Math.random() - 0.5) * 6
      positions[i * 3 + 2] = (Math.random() - 0.5) * 6

      // Blue palette matching UI (#2563eb → #60a5fa range)
      const mix = Math.random()
      colors[i * 3] = 0.1 * (1 - mix) + 0.38 * mix       // R: dark blue → lighter blue
      colors[i * 3 + 1] = 0.25 * (1 - mix) + 0.65 * mix  // G
      colors[i * 3 + 2] = 0.8 + 0.2 * mix                 // B: strong blue channel

      sizes[i] = Math.random() * 0.15 + 0.03
      velocities[i * 3] = 0
      velocities[i * 3 + 1] = 0
      velocities[i * 3 + 2] = 0
      phases[i] = Math.random() * Math.PI * 2
    }

    // Initialize targets to sphere
    const initPts = generateSphere(N)
    for (let i = 0; i < N; i++) {
      targets[i * 3] = initPts[i].x
      targets[i * 3 + 1] = initPts[i].y
      targets[i * 3 + 2] = initPts[i].z
    }

    geo.setAttribute("position", new THREE.BufferAttribute(positions, 3))
    geo.setAttribute("myColor", new THREE.BufferAttribute(colors, 3))
    geo.setAttribute("size", new THREE.BufferAttribute(sizes, 1))

    const mat = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uScale: { value: 1.0 },
        uGlow: { value: 1.0 },
        uBrightness: { value: 1.0 },
      },
      vertexShader: `
        attribute float size;
        attribute vec3 myColor;
        varying vec3 vColor;
        uniform float uTime;
        uniform float uScale;
        uniform float uGlow;
        uniform float uBrightness;
        void main() {
          vColor = myColor * uBrightness;
          vec4 mv = modelViewMatrix * vec4(position * uScale, 1.0);
          gl_Position = projectionMatrix * mv;
          float pulse = 1.0 + 0.1 * sin(uTime * 3.0 + position.x * 2.0);
          gl_PointSize = size * pulse * uGlow * (45.0 / -mv.z);
        }
      `,
      fragmentShader: `
        varying vec3 vColor;
        void main() {
          vec2 uv = gl_PointCoord - 0.5;
          float r = length(uv);
          float glow = 1.0 - smoothstep(0.0, 0.4, r);
          gl_FragColor = vec4((vColor * 0.75) + (glow * 0.03), 0.85);
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })

    const points = new THREE.Points(geo, mat)
    scene.add(points)

    // Grid
    const gridHelper = new THREE.GridHelper(20, 40, 0x0a1a3a, 0x060e1f)
    gridHelper.position.y = -3.5
    scene.add(gridHelper)

    sceneRef.current = {
      renderer, scene, camera, geo, mat, points, positions, velocities,
      colors, sizes, targets, phases, N,
    }

    // ── POST-PROCESSING ──
    const composer = new EffectComposer(renderer)
    composer.addPass(new RenderPass(scene, camera))
    const bloomPass = new UnrealBloomPass(
      new THREE.Vector2(W, H),
      0.3,   // strength (reduced — subtle glow)
      0.3,   // radius
      0.6    // threshold (higher = less blooms)
    )
    composer.addPass(bloomPass)

    let frameId, t = 0
    let gestureColor = [0.15, 0.39, 0.92]  // #2563eb blue
    let currentDamping = 0.88

    // ── VOICE-REACTIVE STATE ──
    // These are the target values driven by voiceState
    let targetExpansion = 1.0
    let targetSpringK = 0.06
    let targetBrightness = 1.0
    let targetRotSpeed = 0.002
    let currentExpansion = 1.0
    let currentSpringK = 0.06
    let currentBrightness = 1.0
    let currentRotSpeed = 0.002

    // Pulse wave state for speaking/listening effects
    let pulsePhase = 0
    let pulseAmplitude = 0
    let targetPulseAmplitude = 0

    const animate = () => {
      frameId = requestAnimationFrame(animate)
      t += 0.012

      mat.uniforms.uTime.value = t

      // ── READ VOICE STATE AND SET TARGETS ──
      const vs = voiceStateRef.current
      switch (vs) {
        case "listening":
          // CONTRACT: particles pull inward tight, pulse gently
          targetExpansion = 0.55
          targetSpringK = 0.18
          targetBrightness = 0.9
          targetRotSpeed = 0.006
          targetPulseAmplitude = 0.08
          break
        case "speaking":
          // EXPAND: particles push outward, strong ripple
          targetExpansion = 1.6
          targetSpringK = 0.03
          targetBrightness = 1.1
          targetRotSpeed = 0.008
          targetPulseAmplitude = 0.15
          break
        case "sleeping":
          // DIM: particles slow, dim, gentle drift
          targetExpansion = 0.9
          targetSpringK = 0.02
          targetBrightness = 0.2
          targetRotSpeed = 0.0005
          targetPulseAmplitude = 0
          break
        default: // idle
          targetExpansion = 1.0
          targetSpringK = 0.06
          targetBrightness = 0.6
          targetRotSpeed = 0.002
          targetPulseAmplitude = 0
          break
      }

      // Smooth lerp toward targets
      const lerpSpeed = 0.04
      currentExpansion += (targetExpansion - currentExpansion) * lerpSpeed
      currentSpringK += (targetSpringK - currentSpringK) * lerpSpeed
      currentBrightness += (targetBrightness - currentBrightness) * lerpSpeed
      currentRotSpeed += (targetRotSpeed - currentRotSpeed) * lerpSpeed
      pulseAmplitude += (targetPulseAmplitude - pulseAmplitude) * lerpSpeed
      pulsePhase += 0.15

      // Voice-reactive breathing: sinusoidal expansion modulation
      const breathScale = currentExpansion + Math.sin(pulsePhase) * pulseAmplitude

      mat.uniforms.uScale.value = breathScale
      mat.uniforms.uBrightness.value = currentBrightness
      mat.uniforms.uGlow.value += (1.0 - mat.uniforms.uGlow.value) * 0.06

      // ── PARTICLE PHYSICS ──
      const pos = geo.attributes.position.array
      for (let i = 0; i < N; i++) {
        const ix = i * 3, iy = i * 3 + 1, iz = i * 3 + 2

        // Spring force toward target sphere
        velocities[ix] += (targets[ix] - pos[ix]) * currentSpringK
        velocities[iy] += (targets[iy] - pos[iy]) * currentSpringK
        velocities[iz] += (targets[iz] - pos[iz]) * currentSpringK

        // Voice-reactive radial force
        if (vs === "speaking") {
          // Outward ripple wave
          const distFromCenter = Math.sqrt(pos[ix] * pos[ix] + pos[iy] * pos[iy] + pos[iz] * pos[iz])
          if (distFromCenter > 0.1) {
            const ripple = Math.sin(distFromCenter * 3 - t * 8) * 0.012
            velocities[ix] += (pos[ix] / distFromCenter) * ripple
            velocities[iy] += (pos[iy] / distFromCenter) * ripple
            velocities[iz] += (pos[iz] / distFromCenter) * ripple
          }
        } else if (vs === "listening") {
          // Inward pulse — gentle contraction wave
          const distFromCenter = Math.sqrt(pos[ix] * pos[ix] + pos[iy] * pos[iy] + pos[iz] * pos[iz])
          if (distFromCenter > 0.1) {
            const pulse = Math.sin(t * 6) * 0.004
            velocities[ix] -= (pos[ix] / distFromCenter) * pulse
            velocities[iy] -= (pos[iy] / distFromCenter) * pulse
            velocities[iz] -= (pos[iz] / distFromCenter) * pulse
          }
        }

        // Organic drift
        velocities[ix] += Math.sin(t * 0.8 + phases[i]) * 0.0004
        velocities[iy] += Math.cos(t * 0.6 + phases[i] * 1.3) * 0.0004
        velocities[iz] += Math.sin(t * 0.7 + phases[i] * 0.7) * 0.0002

        // Apply velocity
        pos[ix] += velocities[ix]
        pos[iy] += velocities[iy]
        pos[iz] += velocities[iz]

        // Damping
        velocities[ix] *= currentDamping
        velocities[iy] *= currentDamping
        velocities[iz] *= currentDamping
      }
      geo.attributes.position.needsUpdate = true

      // Rotation
      points.rotation.y += currentRotSpeed
      points.rotation.x += currentRotSpeed * 0.3

      // Color lerp
      const colArray = geo.attributes.myColor.array
      for (let i = 0; i < N; i++) {
        colArray[i * 3] += (gestureColor[0] - colArray[i * 3]) * 0.02
        colArray[i * 3 + 1] += (gestureColor[1] - colArray[i * 3 + 1]) * 0.02
        colArray[i * 3 + 2] += (gestureColor[2] - colArray[i * 3 + 2]) * 0.02
      }
      geo.attributes.myColor.needsUpdate = true

      composer.render()
    }
    animate()

    // Expose controls
    sceneRef.current.setColor = (col) => { gestureColor = col }

    const onResize = () => {
      const W2 = el.clientWidth, H2 = el.clientHeight
      camera.aspect = W2 / H2
      camera.updateProjectionMatrix()
      renderer.setSize(W2, H2)
      composer.setSize(W2, H2)
    }
    window.addEventListener("resize", onResize)

    return () => {
      cancelAnimationFrame(frameId)
      window.removeEventListener("resize", onResize)
      renderer.dispose()
      if (el.contains(renderer.domElement)) el.removeChild(renderer.domElement)
    }
  }, [])

  return (
    <div style={{ position: "fixed", inset: 0, zIndex: 0, overflow: "hidden" }}>
      <MatrixRain opacity={voiceState === "sleeping" ? 0.04 : 0.1} />
      <div ref={mountRef} style={{ position: "absolute", inset: 0, zIndex: 1 }} />
      <Scanlines />
    </div>
  )
}
