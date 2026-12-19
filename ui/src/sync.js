import * as Y from 'yjs'
import { IndexeddbPersistence } from 'y-indexeddb'
import { WebrtcProvider } from 'y-webrtc'

const MAX_REMOVAL_BYTES = 2 * 1024 * 1024
const MAX_ROOM_EVENTS = 100

function isPrivateIpv4(hostname) {
  const parts = hostname.split('.')
  if (parts.length !== 4 || parts.some((part) => !/^\d{1,3}$/.test(part) || Number(part) > 255)) return false
  const [a, b] = parts.map(Number)
  return a === 10 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168)
}

function isLocalHostname(hostname) {
  const host = hostname.replace(/^\[|\]$/g, '').toLowerCase()
  return (
    host === 'localhost' ||
    host.endsWith('.local') ||
    isPrivateIpv4(host) ||
    host === '::1' ||
    host.startsWith('fc') ||
    host.startsWith('fd') ||
    /^fe[89ab]/.test(host)
  )
}

export function validateLanSignalingUrl(rawUrl) {
  if (typeof rawUrl !== 'string' || rawUrl.trim() === '') {
    throw new Error('LAN signaling is not configured. Set VITE_LAN_SIGNALING_URL to a local ws:// address.')
  }
  let url
  try {
    url = new URL(rawUrl)
  } catch {
    throw new Error('LAN signaling URL is invalid.')
  }
  if (url.protocol !== 'ws:' || url.username || url.password || url.search || url.hash) {
    throw new Error('Signaling must use a plain ws:// LAN URL without credentials, query, or fragment.')
  }
  if (!isLocalHostname(url.hostname)) {
    throw new Error('Signaling host must be localhost, a private LAN IP, an IPv6 local address, or a .local name.')
  }
  return url.toString()
}

export function validateRoomCode(room) {
  if (typeof room !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9_-]{15,63}$/.test(room)) {
    throw new Error('Room code must be 16–64 letters, numbers, hyphens, or underscores.')
  }
}

function newEventId() {
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16))
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
}

function isRemovalEvent(value) {
  return Boolean(
    value &&
      typeof value === 'object' &&
      value.schemaVersion === 1 &&
      value.kind === 'removal' &&
      typeof value.id === 'string' &&
      typeof value.sceneId === 'string' &&
      typeof value.blockId === 'string' &&
      Number.isSafeInteger(value.actor) &&
      value.payload &&
      typeof value.payload === 'object' &&
      !Array.isArray(value.payload),
  )
}

export async function createSquadSync({ room, passphrase = '', signalingUrl, onRemoval, onStatus }) {
  validateRoomCode(room)
  const signaling = validateLanSignalingUrl(signalingUrl)
  if (typeof onRemoval !== 'function' || typeof onStatus !== 'function') {
    throw new TypeError('Squad sync requires removal and status callbacks.')
  }
  if (passphrase && (passphrase.length < 8 || passphrase.length > 128)) {
    throw new Error('Room passphrase must be 8–128 characters when provided.')
  }
  if (passphrase && !globalThis.crypto?.subtle) {
    throw new Error('A passphrase requires a secure browser context (HTTPS or localhost).')
  }

  const doc = new Y.Doc()
  const persistence = new IndexeddbPersistence(`subsurface-${room}`, doc)
  let provider
  let disposed = false
  const seen = new Set()
  const removals = doc.getArray('removals')

  const dispatch = () => {
    for (const event of removals.toArray()) {
      if (!isRemovalEvent(event) || seen.has(event.id)) continue
      seen.add(event.id)
      if (event.actor !== doc.clientID) onRemoval(event)
    }
  }
  removals.observe(dispatch)

  try {
    await persistence.whenSynced
    const options = {
      signaling: [signaling],
      filterBcConns: true,
      peerOpts: { config: { iceServers: [] } },
    }
    if (passphrase) options.password = passphrase
    provider = new WebrtcProvider(room, doc, options)
  } catch (error) {
    removals.unobserve(dispatch)
    await persistence.destroy()
    doc.destroy()
    throw error
  }

  const statusTimer = setTimeout(() => {
    if (!disposed) onStatus({ state: 'waiting', peers: 0, message: 'No peer connected yet; check the LAN signaling host and firewall.' })
  }, 15000)
  provider.on('peers', ({ webrtcPeers = [] } = {}) => {
    clearTimeout(statusTimer)
    onStatus({
      state: webrtcPeers.length ? 'connected' : 'waiting',
      peers: webrtcPeers.length,
      message: webrtcPeers.length ? `${webrtcPeers.length} peer(s) connected over WebRTC.` : 'Waiting for another device in this room.',
    })
  })
  provider.on('synced', ({ synced } = {}) => {
    if (synced) dispatch()
  })
  onStatus({ state: 'connecting', peers: 0, message: 'Connecting to the configured LAN signaling host…' })
  dispatch()

  return {
    publishRemoval({ sceneId, blockId, payload }) {
      if (disposed) throw new Error('LAN sync room is closed.')
      if (typeof sceneId !== 'string' || !sceneId || typeof blockId !== 'string' || !blockId) {
        throw new Error('Cannot sync a removal without a scene and block ID.')
      }
      if (removals.length >= MAX_ROOM_EVENTS) {
        throw new Error('This room reached its 100-action history limit; start a new room.')
      }
      const event = {
        schemaVersion: 1,
        kind: 'removal',
        id: newEventId(),
        actor: doc.clientID,
        sceneId,
        blockId,
        payload,
      }
      if (!isRemovalEvent(event) || new TextEncoder().encode(JSON.stringify(event)).byteLength > MAX_REMOVAL_BYTES) {
        throw new Error('Removal response is invalid or exceeds the 2 MB LAN sync limit.')
      }
      seen.add(event.id)
      removals.push([event])
      return event.id
    },
    async destroy() {
      if (disposed) return
      disposed = true
      clearTimeout(statusTimer)
      removals.unobserve(dispatch)
      provider.destroy()
      await persistence.destroy()
      doc.destroy()
    },
  }
}
