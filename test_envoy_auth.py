import base64
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import envoy_auth as auth


def jwt(seconds=3600):
    data = json.dumps({"exp": int(time.time()) + seconds}).encode()
    return "a." + base64.urlsafe_b64encode(data).decode().rstrip("=") + ".c"


def response(status=200, text=""):
    result = Mock(status_code=status, text=text)
    result.json.return_value = {"session_id": "test"}
    return result


class AuthTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "token.txt"
        self.path.write_text(jwt(200))
        self.gateway = auth.Gateway("gateway", "serial", "user", "pass", "", self.path)
        self.addCleanup(self.gateway.active[1].close)
        self.token = jwt()
        self.html = response(text=f'<textarea id="t">{self.token}</textarea>')

    def attempt(self, replies):
        with patch.object(auth.requests.Session, "post", side_effect=replies) as post:
            self.result = self.gateway.refresh()
            self.urls = [call.args[0] for call in post.call_args_list]
            self.addCleanup(self.gateway.active[1].close)

    def test_entrez(self):
        self.attempt([response(302), self.html, response()])
        self.assertTrue(self.result)
        self.assertEqual(self.path.read_text(), self.token)
        self.assertTrue(self.urls[1].endswith("/entrez_tokens"))
        self.assertTrue(self.urls[2].endswith("/auth/check_jwt"))

    def test_fallback(self):
        self.attempt([response(), response(502), response(), response(text=self.token), response()])
        self.assertTrue(self.result)
        self.assertTrue(self.urls[3].endswith("/tokens"))

    def test_outage(self):
        old = self.gateway.active
        self.attempt([response(502), response(), response(502)])
        self.assertFalse(self.result)
        self.assertIs(old, self.gateway.active)
        self.assertEqual(self.path.read_text(), old[0])

    def test_rejected_candidate(self):
        old = self.gateway.active
        self.attempt([response(), self.html, response(401), response(502)])
        self.assertFalse(self.result)
        self.assertIs(old, self.gateway.active)

    def test_bad_tokens(self):
        self.attempt([response(), response(text="<textarea>Error</textarea>"),
                      response(), response(text=jwt(-60))])
        self.assertFalse(self.result)
        self.assertEqual(len(self.urls), 4)

    def test_session_reuse(self):
        client = self.gateway.active[1]
        client.post = Mock(return_value=response())
        client.get = Mock(side_effect=[response(), response(), response(401), response(401)])
        for _ in range(2):
            self.gateway.get("local")
        self.assertEqual(client.post.call_count, 1)
        with self.assertRaises(auth.EnvoyAuthError):
            self.gateway.get("local")
        self.assertTrue(self.gateway.wake.is_set())

    def test_manual(self):
        manual = auth.Gateway("gateway", "serial", "", "", "manual", self.path)
        with patch.object(manual, "refresh") as refresh:
            manual.run()
            refresh.assert_not_called()
        manual.active[1].close()

    def test_retry(self):
        with patch.object(self.gateway, "refresh", return_value=False), \
                patch.object(auth.time, "sleep", side_effect=InterruptedError) as sleep:
            with self.assertRaises(InterruptedError):
                self.gateway.run()
            sleep.assert_called_once_with(60)


if __name__ == "__main__":
    unittest.main()
