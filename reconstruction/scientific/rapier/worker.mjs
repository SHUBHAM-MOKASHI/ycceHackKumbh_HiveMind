// Isolated Rapier3D rigid-body worker. Invoked by the Python scientific API as a subprocess.
//
// Protocol (stdin -> stdout, one JSON document each way):
//   request:  {"protocol": "subsurface.rapier.v1", "op": "version" | "simulate", ...}
//   response: {"ok": true, ...} or {"ok": false, "error": {"code", "message"}}
//
// Frame: the scientific metric frame is used directly. x right, y forward, z up, gravity -9.81 along z.
// Rapier does not impose an axis convention, so no conversion happens here. Quaternions are [x, y, z, w],
// the same convention as Rapier, PyBullet and the scene contract.
//
// The package is resolved from the locally installed ui/node_modules via a path anchored to this file.
// That makes resolution independent of the current working directory. Nothing is downloaded at runtime.

import { createRequire } from 'node:module'
import { readFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const PROTOCOL = 'subsurface.rapier.v1'
export const GRAVITY = -9.81
export const GROUND_FRICTION = 0.6 // documented modelling assumption, stated in every result
export const GROUND_HALF = 50.0
export const LIMITS = Object.freeze({
  maxInputBytes: 2_000_000,
  maxObjects: 400,
  maxSettleSteps: 2400,
  maxRemovalSteps: 4800,
  maxWallMs: 30_000,
  maxRecordEvery: 240,
})
export const TIMESTEP = 1 / 240

const here = path.dirname(fileURLToPath(import.meta.url))
const uiPackageJson = path.resolve(here, '../../../ui/package.json')
const requireFromUi = createRequire(uiPackageJson)
const RAPIER_PKG_JSON = path.join(path.dirname(uiPackageJson), 'node_modules', '@dimforge', 'rapier3d-compat', 'package.json')

export class WorkerError extends Error {
  constructor(code, message) {
    super(message)
    this.code = code
  }
}

export function enginePackageVersion() {
  return JSON.parse(readFileSync(RAPIER_PKG_JSON, 'utf8')).version
}

function num(v, name) {
  if (typeof v !== 'number' || !Number.isFinite(v)) throw new WorkerError('INVALID_INPUT', `${name} must be a finite number.`)
  return v
}
function vec(v, n, name) {
  if (!Array.isArray(v) || v.length !== n) throw new WorkerError('INVALID_INPUT', `${name} must be a ${n}-vector.`)
  return v.map((x, i) => num(x, `${name}[${i}]`))
}

/** Strict validation of the normalised request built by the Python adapter. Throws WorkerError. */
export function validateRequest(req) {
  if (!req || typeof req !== 'object') throw new WorkerError('INVALID_INPUT', 'Request must be a JSON object.')
  if (req.protocol !== PROTOCOL) throw new WorkerError('PROTOCOL', `Protocol must be ${PROTOCOL}.`)
  if (req.units !== 'm') throw new WorkerError('RELATIVE_GEOMETRY', 'Rapier worker accepts metric scenes only (units "m").')
  if (!Array.isArray(req.objects) || req.objects.length === 0) throw new WorkerError('INVALID_INPUT', 'objects must be a non-empty list.')
  if (req.objects.length > LIMITS.maxObjects) throw new WorkerError('LIMIT', `At most ${LIMITS.maxObjects} objects.`)
  const seen = new Set()
  const objects = req.objects.map((o, i) => {
    if (typeof o.id !== 'string' || !o.id) throw new WorkerError('INVALID_INPUT', `objects[${i}].id must be a non-empty string.`)
    if (seen.has(o.id)) throw new WorkerError('INVALID_INPUT', `duplicate object id ${o.id}.`)
    if (o.id === 'ground') throw new WorkerError('INVALID_INPUT', "'ground' is reserved.")
    seen.add(o.id)
    const dims = vec(o.dimensions, 3, `${o.id}.dimensions`)
    if (dims.some((d) => d <= 0)) throw new WorkerError('INVALID_INPUT', `${o.id}: dimensions must be positive.`)
    const quat = vec(o.quat, 4, `${o.id}.quat`)
    const norm = Math.hypot(...quat)
    if (Math.abs(norm - 1) > 1e-6) throw new WorkerError('INVALID_INPUT', `${o.id}: quaternion must be unit length.`)
    const fixed = o.fixed === true
    let mass = null
    if (!fixed) {
      mass = num(o.mass_kg, `${o.id}.mass_kg`)
      if (mass <= 0) throw new WorkerError('INVALID_INPUT', `${o.id}: mass_kg must be positive.`)
      const friction = num(o.friction, `${o.id}.friction`)
      if (friction < 0 || friction > 2) throw new WorkerError('INVALID_INPUT', `${o.id}: friction must be in [0, 2].`)
    }
    const friction = o.friction == null ? 0.5 : num(o.friction, `${o.id}.friction`)
    return {
      id: o.id,
      center: vec(o.center, 3, `${o.id}.center`),
      dims,
      quat,
      fixed,
      mass,
      friction,
    }
  })
  const removeId = req.remove_id ?? null
  if (removeId !== null && !seen.has(removeId)) throw new WorkerError('INVALID_INPUT', `remove_id ${removeId} is not an object.`)
  const cfg = req.config ?? {}
  const settleSteps = Math.trunc(num(cfg.settle_steps ?? 480, 'config.settle_steps'))
  const removalSteps = Math.trunc(num(cfg.removal_steps ?? 960, 'config.removal_steps'))
  const recordEvery = Math.trunc(num(cfg.record_every ?? 24, 'config.record_every'))
  if (settleSteps < 1 || settleSteps > LIMITS.maxSettleSteps) throw new WorkerError('LIMIT', 'settle_steps out of range.')
  if (removalSteps < 1 || removalSteps > LIMITS.maxRemovalSteps) throw new WorkerError('LIMIT', 'removal_steps out of range.')
  if (recordEvery < 1 || recordEvery > LIMITS.maxRecordEvery) throw new WorkerError('LIMIT', 'record_every out of range.')
  const maxWallMs = Math.min(LIMITS.maxWallMs, Math.trunc(num(cfg.max_wall_ms ?? 20000, 'config.max_wall_ms')))
  const solverIterations = Math.trunc(num(cfg.solver_iterations ?? 50, 'config.solver_iterations'))
  if (solverIterations < 1 || solverIterations > 500) throw new WorkerError('LIMIT', 'solver_iterations must be in [1, 500].')
  return { objects, removeId, settleSteps, removalSteps, recordEvery, maxWallMs, solverIterations }
}

function quatDot(a, b) {
  return Math.abs(a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3])
}
function angleBetween(a, b) {
  return 2 * Math.acos(Math.min(1, quatDot(a, b)))
}
function dist(a, b) {
  return Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])
}

/**
 * Builds one world, settles it, then (optionally) removes one body and continues.
 * Both the baseline and removal runs use the identical settle phase, so the removal is the only difference.
 */
export function runWorld(RAPIER, spec, deadline, removeId) {
  const world = new RAPIER.World({ x: 0, y: 0, z: GRAVITY })
  world.timestep = TIMESTEP
  world.numSolverIterations = spec.solverIterations
  const bodies = new Map()
  const colliders = new Map() // handle -> id
  const colliderOf = new Map() // id -> collider
  try {
    const ground = world.createRigidBody(RAPIER.RigidBodyDesc.fixed())
    const groundCol = world.createCollider(
      RAPIER.ColliderDesc.cuboid(GROUND_HALF, GROUND_HALF, 0.5).setTranslation(0, 0, -0.5).setFriction(GROUND_FRICTION).setRestitution(0),
      ground,
    )
    colliders.set(groundCol.handle, { id: 'ground', col: groundCol })

    // Every object exists during settling, so baseline and removal runs share an identical settled state.
    for (const o of spec.objects) {
      const desc = (o.fixed ? RAPIER.RigidBodyDesc.fixed() : RAPIER.RigidBodyDesc.dynamic())
        .setTranslation(...o.center)
        .setRotation({ x: o.quat[0], y: o.quat[1], z: o.quat[2], w: o.quat[3] })
        .setCanSleep(false)
      const body = world.createRigidBody(desc)
      const hx = o.dims[0] / 2, hy = o.dims[1] / 2, hz = o.dims[2] / 2
      let cd = RAPIER.ColliderDesc.cuboid(hx, hy, hz).setFriction(o.friction).setRestitution(0)
      if (!o.fixed) {
        const volume = o.dims[0] * o.dims[1] * o.dims[2]
        cd = cd.setDensity(o.mass / volume) // mass is exactly density * volume
      }
      const col = world.createCollider(cd, body)
      bodies.set(o.id, body)
      colliders.set(col.handle, { id: o.id, col })
      colliderOf.set(o.id, col)
    }

    const poseOf = (id) => {
      const b = bodies.get(id)
      const t = b.translation()
      const r = b.rotation()
      return { position: [t.x, t.y, t.z], quat: [r.x, r.y, r.z, r.w] }
    }
    const allPoses = () => Object.fromEntries([...bodies.keys()].map((id) => [id, poseOf(id)]))
    const checkDeadline = () => {
      if (Date.now() > deadline) throw new WorkerError('SIMULATION_TIMEOUT', 'Simulation exceeded its wall-clock limit.')
    }

    // Settle. Contact impulses are averaged over the last 30 steps to give a steady modelled load.
    const window = Math.min(30, spec.settleSteps)
    const impulseSum = new Map()
    for (let s = 0; s < spec.settleSteps; s++) {
      world.step()
      if (s % 60 === 0) checkDeadline()
      if (s >= spec.settleSteps - window) accumulateContacts(world, RAPIER, colliders, impulseSum)
    }
    const settled = allPoses()
    const contacts = contactsFromSums(impulseSum, window * TIMESTEP, colliders, settled)
    const settleMax = { displacement: 0, rotation: 0 }
    for (const o of spec.objects) {
      const p = settled[o.id]
      settleMax.displacement = Math.max(settleMax.displacement, dist(p.position, o.center))
      settleMax.rotation = Math.max(settleMax.rotation, angleBetween(p.quat, o.quat))
    }

    // Removal phase (or baseline continuation).
    // The removal is applied to the settled state, before the first post-settle step.
    const frames = [{ t_s: 0, poses: settled }]
    if (removeId !== null) {
      const body = bodies.get(removeId)
      world.removeRigidBody(body)
      bodies.delete(removeId)
    }
    for (let s = 1; s <= spec.removalSteps; s++) {
      world.step()
      if (s % 60 === 0) checkDeadline()
      if (s % spec.recordEvery === 0 || s === spec.removalSteps) {
        frames.push({ t_s: s * TIMESTEP, poses: allPoses() })
      }
    }
    const final = allPoses()
    const finalContacts = contactsNow(world, RAPIER, colliders, final)
    return { settled, settleMax, contacts, frames, final, finalContacts }
  } finally {
    world.free()
  }
}

function accumulateContacts(world, RAPIER, colliders, sums) {
  const list = [...colliders.values()]
  for (const { col: c1 } of list) {
    world.contactPairsWith(c1, (c2) => {
      const h = c1.handle
      const other = c2.handle
      if (!(h < other)) return // each unordered pair once
      world.contactPair(c1, c2, (manifold, flipped) => {
        const n = manifold.numContacts()
        let impulse = 0
        for (let i = 0; i < n; i++) impulse += manifold.contactImpulse(i)
        const key = `${h}|${other}`
        const prev = sums.get(key) || { a: h, b: other, impulse: 0, count: 0, normalSum: [0, 0, 0], points: 0, pointSum: [0, 0, 0], flipped: false }
        prev.impulse += impulse
        prev.count += 1
        const nv = manifold.normal()
        // Normal points from shape 1 to shape 2 (flipped swaps the convention). Stored for the reported pair.
        const sign = flipped ? -1 : 1
        prev.normalSum[0] += sign * nv.x
        prev.normalSum[1] += sign * nv.y
        prev.normalSum[2] += sign * nv.z
        const ns = manifold.numSolverContacts()
        for (let i = 0; i < ns; i++) {
          const p = manifold.solverContactPoint(i)
          if (p) {
            prev.pointSum[0] += p.x
            prev.pointSum[1] += p.y
            prev.pointSum[2] += p.z
            prev.points += 1
          }
        }
        sums.set(key, prev)
      })
    })
  }
}

/**
 * Converts accumulated per-step contact impulses into time-averaged normal forces.
 * Force = sum(impulse over the window) / window duration. The window is not divided by the count again.
 * Normal convention: from objects[0] to objects[1] (sorted ids). lower/upper: the body with the smaller
 * z centre is the lower body, so load direction is stated explicitly for stacked contacts.
 */
function contactsFromSums(sums, durationS, colliders, poses) {
  const out = []
  for (const s of sums.values()) {
    const ida = colliders.get(s.a)?.id
    const idb = colliders.get(s.b)?.id
    if (ida === undefined || idb === undefined || s.count === 0) continue
    const meanForce = s.impulse / durationS
    const sign = ida <= idb ? 1 : -1
    const n = s.normalSum.map((v) => (sign * v) / s.count)
    const nl = Math.hypot(...n) || 1
    const point = s.points ? s.pointSum.map((v) => v / s.points) : null
    const objects = [ida, idb].sort()
    const za = poses?.[ida]?.position[2]
    const zb = poses?.[idb]?.position[2]
    const lower = za === undefined || zb === undefined ? null : za <= zb ? ida : idb
    const upper = lower === null ? null : lower === ida ? idb : ida
    out.push({
      objects,
      geometric: true,
      normal: n.map((v) => v / nl),
      position_m: point,
      normal_force_N: meanForce,
      load_transferring: meanForce > 1e-6,
      lower_body: lower,
      upper_body: upper,
    })
  }
  return out.sort((x, y) => (x.objects.join('|') < y.objects.join('|') ? -1 : 1))
}

function contactsNow(world, RAPIER, colliders, poses) {
  const sums = new Map()
  accumulateContacts(world, RAPIER, colliders, sums)
  return contactsFromSums(sums, TIMESTEP, colliders, poses)
}

export async function loadRapier() {
  const RAPIER = requireFromUi('@dimforge/rapier3d-compat')
  await RAPIER.init()
  return RAPIER
}

export async function handle(req, { startedAt = Date.now() } = {}) {
  if (req.op === 'version') {
    const RAPIER = await loadRapier()
    return { ok: true, engine: { name: 'rapier3d-compat', version: enginePackageVersion(), wasm_loaded: !!RAPIER } }
  }
  if (req.op !== 'simulate') throw new WorkerError('INVALID_INPUT', 'op must be version or simulate.')
  const spec = validateRequest(req)
  const RAPIER = await loadRapier()
  const deadline = startedAt + spec.maxWallMs

  const baseline = runWorld(RAPIER, spec, deadline, null)
  const removal = spec.removeId === null ? null : runWorld(RAPIER, spec, deadline, spec.removeId)

  // Reported positions come from the settled state of the same world, so the initial-stability test is exact.
  const initialPositions = {}
  const initialQuats = {}
  for (const o of spec.objects) {
    if (o.id === spec.removeId) continue
    initialPositions[o.id] = o.center
    initialQuats[o.id] = o.quat
  }
  const result = {
    ok: true,
    protocol: PROTOCOL,
    engine: { name: 'rapier3d-compat', version: enginePackageVersion() },
    timestep_s: TIMESTEP,
    gravity_z_m_s2: GRAVITY,
    solver_iterations: spec.solverIterations,
    ground_friction: GROUND_FRICTION,
    settle_steps: spec.settleSteps,
    removal_steps: spec.removalSteps,
    initial_settle_max_m: baseline.settleMax.displacement,
    initial_settle_max_rad: baseline.settleMax.rotation,
    initial_positions: initialPositions,
    initial_contacts: baseline.contacts,
    settled_poses: baseline.settled,
    baseline_frames: baseline.frames,
    baseline_final: baseline.final,
    computation_ms: Date.now() - startedAt,
  }
  if (removal) {
    result.removed_id = spec.removeId
    result.frames = removal.frames
    result.final_poses = removal.final
    result.final_contacts = removal.finalContacts
    result.removal_settled_poses = removal.settled
  }
  return result
}

// CLI entry point: read stdin, write one JSON line. Never throws to the parent.
async function main() {
  const chunks = []
  let size = 0
  for await (const chunk of process.stdin) {
    size += chunk.length
    if (size > LIMITS.maxInputBytes) {
      process.stdout.write(JSON.stringify({ ok: false, error: { code: 'INPUT_TOO_LARGE', message: 'Input exceeds the size limit.' } }))
      process.exit(0)
    }
    chunks.push(chunk)
  }
  const startedAt = Date.now()
  let out
  try {
    const req = JSON.parse(Buffer.concat(chunks).toString('utf8'))
    out = await handle(req, { startedAt })
  } catch (err) {
    const code = err instanceof WorkerError ? err.code : 'ENGINE_ERROR'
    out = { ok: false, error: { code, message: err.message } }
  }
  process.stdout.write(JSON.stringify(out))
  process.exit(0)
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main()
}
