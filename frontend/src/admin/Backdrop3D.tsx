import { useEffect, useRef } from 'react'
import {
  AdditiveBlending,
  BufferGeometry,
  Color,
  EdgesGeometry,
  Float32BufferAttribute,
  Group,
  IcosahedronGeometry,
  LineBasicMaterial,
  LineSegments,
  OctahedronGeometry,
  PerspectiveCamera,
  Points,
  PointsMaterial,
  Scene,
  WebGLRenderer,
} from 'three'

/**
 * A slow, decorative 3D scene behind the login screen: a glowing wireframe crystal, a few
 * orbiting shards and a field of stars, tinted with the brand accent and nudged by the mouse.
 *
 * It's deliberately only on the login screen, loaded on demand (three.js is large), and polite:
 *  - one still frame, no animation, if the visitor asked for reduced motion
 *  - pauses when the tab is hidden
 *  - tells the parent when WebGL isn't available, so it can fall back to a plain gradient
 *  - frees all of its GPU memory when it goes away
 */
export default function Backdrop3D({ onUnavailable }: { onUnavailable?: () => void }) {
  const hostRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const host = hostRef.current
    if (!host) return

    let renderer: WebGLRenderer
    try {
      renderer = new WebGLRenderer({ antialias: true, alpha: true })
    } catch {
      onUnavailable?.()
      return
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.domElement.setAttribute('aria-hidden', 'true')
    renderer.domElement.style.cssText = 'display:block;width:100%;height:100%'
    host.append(renderer.domElement)

    const accent = new Color(getComputedStyle(document.documentElement).getPropertyValue('--accent').trim() || '#ff5b2e')
    const scene = new Scene()
    const camera = new PerspectiveCamera(50, 1, 0.1, 100)
    camera.position.z = 9

    const disposables: { dispose(): void }[] = []
    const track = <T extends { dispose(): void }>(item: T): T => {
      disposables.push(item)
      return item
    }

    const world = new Group()
    scene.add(world)

    const crystalGeo = track(new IcosahedronGeometry(2.3, 1))
    const crystalEdges = track(new EdgesGeometry(crystalGeo))
    const crystal = new LineSegments(crystalEdges, track(new LineBasicMaterial({ color: accent })))
    world.add(crystal)

    const shell = new LineSegments(
      track(new EdgesGeometry(track(new IcosahedronGeometry(3.4, 0)))),
      track(new LineBasicMaterial({ color: accent, transparent: true, opacity: 0.25 })),
    )
    world.add(shell)

    const shardGeo = track(new EdgesGeometry(track(new OctahedronGeometry(0.28))))
    const shardMat = track(new LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.55 }))
    const shards: { mesh: LineSegments; angle: number; radius: number; speed: number; tilt: number }[] = []
    for (let i = 0; i < 16; i++) {
      const mesh = new LineSegments(shardGeo, shardMat)
      const entry = { mesh, angle: (i / 16) * Math.PI * 2, radius: 4 + (i % 4) * 0.55, speed: 0.12 + (i % 5) * 0.03, tilt: (i % 3) * 0.5 - 0.5 }
      shards.push(entry)
      world.add(mesh)
    }

    const starCount = 500
    const positions = new Float32Array(starCount * 3)
    for (let i = 0; i < starCount; i++) {
      const r = 12 + Math.random() * 18
      const theta = Math.random() * Math.PI * 2
      const phi = Math.acos(2 * Math.random() - 1)
      positions.set([r * Math.sin(phi) * Math.cos(theta), r * Math.sin(phi) * Math.sin(theta), r * Math.cos(phi)], i * 3)
    }
    const starGeo = track(new BufferGeometry())
    starGeo.setAttribute('position', new Float32BufferAttribute(positions, 3))
    const stars = new Points(starGeo, track(new PointsMaterial({ color: 0xffffff, size: 0.05, transparent: true, opacity: 0.6, blending: AdditiveBlending, depthWrite: false })))
    scene.add(stars)

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    const pointer = { x: 0, y: 0 }
    const eased = { x: 0, y: 0 }

    function resize() {
      const width = host!.clientWidth || 1
      const height = host!.clientHeight || 1
      renderer.setSize(width, height, false)
      camera.aspect = width / height
      // On narrow screens pull the camera back so the crystal is never cropped.
      camera.position.z = width / height < 1 ? 13 : 9
      camera.updateProjectionMatrix()
    }

    const clock = { last: performance.now() }
    let frame = 0
    function draw(now: number) {
      const dt = Math.min((now - clock.last) / 1000, 0.1)
      clock.last = now
      eased.x += (pointer.x - eased.x) * 0.04
      eased.y += (pointer.y - eased.y) * 0.04
      crystal.rotation.y += dt * 0.18
      crystal.rotation.x += dt * 0.07
      shell.rotation.y -= dt * 0.08
      for (const s of shards) {
        s.angle += dt * s.speed
        s.mesh.position.set(Math.cos(s.angle) * s.radius, Math.sin(s.angle * 1.3) * 1.6 + s.tilt, Math.sin(s.angle) * s.radius * 0.6)
        s.mesh.rotation.x += dt * 0.8
        s.mesh.rotation.y += dt * 0.6
      }
      stars.rotation.y += dt * 0.01
      world.rotation.y = eased.x * 0.35
      world.rotation.x = eased.y * 0.2
      renderer.render(scene, camera)
    }
    function loop(now: number) {
      draw(now)
      frame = requestAnimationFrame(loop)
    }
    function start() {
      if (!frame && !reducedMotion) {
        clock.last = performance.now()
        frame = requestAnimationFrame(loop)
      }
    }
    function stop() {
      cancelAnimationFrame(frame)
      frame = 0
    }

    const onPointer = (event: PointerEvent) => {
      pointer.x = (event.clientX / window.innerWidth) * 2 - 1
      pointer.y = (event.clientY / window.innerHeight) * 2 - 1
    }
    const onVisibility = () => (document.hidden ? stop() : start())
    const observer = new ResizeObserver(() => {
      resize()
      if (reducedMotion) draw(performance.now()) // keep the still frame the right shape
    })

    resize()
    observer.observe(host)
    window.addEventListener('pointermove', onPointer, { passive: true })
    document.addEventListener('visibilitychange', onVisibility)
    if (reducedMotion) draw(performance.now())
    else start()

    return () => {
      stop()
      observer.disconnect()
      window.removeEventListener('pointermove', onPointer)
      document.removeEventListener('visibilitychange', onVisibility)
      for (const item of disposables) item.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
      renderer.domElement.remove()
    }
  }, [onUnavailable])

  return <div ref={hostRef} aria-hidden="true" data-testid="backdrop-3d" className="absolute inset-0" />
}
