import unittest

from tools.no_external_urls import external_urls


class ExternalUrlTests(unittest.TestCase):
    def test_allows_local_urls_and_svg_namespace(self):
        self.assertEqual(
            external_urls(
                'fetch("http://127.0.0.1:8000/api"); '
                'const svg="http://www.w3.org/2000/svg"; '
                'const signaling="ws://192.168.1.20:4444";'
            ),
            [],
        )

    def test_reports_remote_origins(self):
        self.assertEqual(
            external_urls('<script src="https://cdn.example.test/app.js"></script>'),
            ["https://cdn.example.test/app.js"],
        )

    def test_reports_public_websocket_endpoints_and_ignores_dependency_diagnostics(self):
        self.assertEqual(
            external_urls(
                'new WebSocket("wss://public.example.test/signal"); '
                'console.error("https://github.com/yjs/yjs/issues/438");'
            ),
            ["wss://public.example.test/signal"],
        )

    def test_reports_public_ice_servers(self):
        self.assertEqual(
            external_urls('iceServers: [{ urls: "stun:stun.example.test:3478" }]'),
            ["stun:stun.example.test:3478"],
        )


if __name__ == "__main__":
    unittest.main()
