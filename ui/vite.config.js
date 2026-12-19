import { defineConfig, loadEnv } from 'vite'

function disablePublicWebrtcDefaults() {
  return {
    name: 'disable-public-webrtc-signaling-and-ice-defaults',
    enforce: 'pre',
    transform(source, id) {
      const normalizedId = id.replaceAll('\\', '/')
      if (normalizedId.includes('/node_modules/y-webrtc/src/y-webrtc.js')) {
        const patched = source.replace(/signaling\s*=\s*\[[^\]]*wss?:\/\/[^\]]*\]/, 'signaling = []')
        if (patched === source && /wss?:\/\//.test(source)) {
          throw new Error('Could not remove y-webrtc public signaling defaults; review the dependency update.')
        }
        return patched === source ? null : { code: patched, map: null }
      }
      if (normalizedId.includes('/node_modules/simple-peer/simplepeer.min.js')) {
        const patched = source.replace(
          /p\.config=\{iceServers:\[\{urls:\[[^\]]*\]\}\],sdpSemantics:"unified-plan"\}/,
          'p.config={iceServers:[],sdpSemantics:"unified-plan"}',
        )
        if (patched === source && /stun:|turn:/.test(source)) {
          throw new Error('Could not remove simple-peer public ICE defaults; review the dependency update.')
        }
        return patched === source ? null : { code: patched, map: null }
      }
      return null
    },
  }
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  return {
    plugins: [disablePublicWebrtcDefaults()],
    // Keep the default local-only; opt in to LAN access for an isolated squad session.
    server: {
      host: env.VITE_HOST || 'localhost',
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true,
        },
      },
    },
    build: {
      outDir: 'dist',
      emptyOutDir: true,
    },
  }
})
