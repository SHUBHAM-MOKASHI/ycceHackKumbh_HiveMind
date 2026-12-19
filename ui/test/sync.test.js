import test from 'node:test'
import assert from 'node:assert/strict'
import { validateLanSignalingUrl, validateRoomCode } from '../src/sync.js'

test('LAN signaling accepts local hosts only', () => {
  assert.equal(validateLanSignalingUrl('ws://192.168.1.20:4444'), 'ws://192.168.1.20:4444/')
  assert.equal(validateLanSignalingUrl('ws://signal.local:4444'), 'ws://signal.local:4444/')
  assert.equal(validateLanSignalingUrl('ws://localhost:4444'), 'ws://localhost:4444/')
})

test('LAN signaling rejects public hosts and non-WebSocket schemes', () => {
  assert.throws(() => validateLanSignalingUrl('wss://signal.example:4444'), /plain ws:\/\/ LAN URL/)
  assert.throws(() => validateLanSignalingUrl('ws://8.8.8.8:4444'), /private LAN/)
  assert.throws(() => validateLanSignalingUrl('ws://signal.example:4444'), /private LAN/)
})

test('room codes have enough length to act as a private LAN invite', () => {
  assert.doesNotThrow(() => validateRoomCode('8d01fa7bcac238e20d970e3b'))
  assert.throws(() => validateRoomCode('team-room'), /16–64/)
  assert.throws(() => validateRoomCode('invalid room code 123'), /16–64/)
})
