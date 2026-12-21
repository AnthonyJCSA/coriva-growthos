"""Offline regression tests: every HTTP request is intercepted in-process."""
import contextlib
import io
import json
import unittest
from urllib.parse import parse_qs

import httpx

from app import moodle55_contract as contract
from app import moodle55_diagnostics as diag


CAMPUS = "https://example.invalid/educacioncontinua"
TOKEN = "abcd" * 8
EMAIL = "private@example.invalid"
HEALTH = "local_microlabbridge_health"
ENROL = "local_microlabbridge_enrol"
HEALTH_RESULT = {
    "ready": True, "productionready": True, "branch": "405", "courseid": 7,
    "shortname": "ACL-MICROLAB-PRO", "contract": "microlab-course7-v1",
}
ENROL_RESULT = {"enrolled": True, "userid": 22, "courseid": 7, "contract": "microlab-course7-v1"}
ENROL_PARAMS = {
    "externalid": "coriva_" + "a" * 40, "firstname": "María", "lastname": "Pérez",
    "email": EMAIL, "plan": "pro", "mode": "pilot",
}


class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    def test_token_states(self):
        for value, expected in [
            ("", "missing"), (" \t", "missing"), (None, "missing"),
            (TOKEN, "configured"), (" " + TOKEN + "\n", "configured"),
            ("invalido", "invalid"), (TOKEN + "é", "invalid"),
            (TOKEN + " " + TOKEN, "invalid"), ("<TOKEN>", "invalid"),
        ]:
            with self.subTest(expected=expected):
                self.assertEqual(diag.token_state(value), expected)

    async def check(self, *, response=None, error=None, expected="ok", status=None,
                    function=HEALTH, params=None, token=TOKEN, requests=1):
        params = params or {}
        count = 0

        def handler(request):
            nonlocal count
            count += 1
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), CAMPUS + "/webservice/rest/server.php")
            self.assertEqual(request.headers["content-type"], "application/x-www-form-urlencoded")
            self.assertEqual(parse_qs(request.content.decode()), {
                k: [v] for k, v in {
                    **params, "wstoken": token.strip(), "wsfunction": function, "moodlewsrestformat": "json",
                }.items()
            })
            if error:
                raise error("secret " + TOKEN)
            return response

        buf = io.StringIO()
        result = None
        with contextlib.redirect_stdout(buf):
            try:
                result = await diag.call(CAMPUS, token, function, params, transport=httpx.MockTransport(handler))
                self.assertEqual(expected, "ok")
            except diag.CampusRemoteError as exc:
                self.assertEqual(exc.code, expected)
                self.assertNotIn(TOKEN, diag.describe_error(exc))
        self.assertEqual(count, requests)
        output = buf.getvalue()
        self.assertNotIn(TOKEN, output)
        self.assertNotIn(EMAIL, output)
        self.assertNotIn("PRIVATE_PAYLOAD", output)
        record = json.loads(output)
        self.assertEqual(record["result"], expected)
        self.assertEqual(record["http"], status)
        self.assertTrue(record["ref"])
        return result

    async def test_valid_health_and_enrol_contracts(self):
        self.assertTrue(contract.health_ok(await self.check(response=httpx.Response(200, json=HEALTH_RESULT), status=200)))
        self.assertTrue(contract.enrollment_ok(await self.check(
            response=httpx.Response(200, json=ENROL_RESULT), status=200, function=ENROL, params=ENROL_PARAMS
        )))
        wrong = dict(HEALTH_RESULT, courseid=8)
        self.assertFalse(contract.health_ok(await self.check(response=httpx.Response(200, json=wrong), status=200)))

    async def test_invalid_credentials_never_contact_remote(self):
        for token, expected in [("", "token_missing"), ("invalid", "token_format"), (TOKEN + "é", "token_format")]:
            with self.subTest(expected=expected):
                await self.check(token=token, expected=expected, requests=0)
        await self.check(function="unregistered", expected="invalid_function", requests=0)

    async def test_denials_preserve_status_and_do_not_retry(self):
        for status, expected in [(403, "http_403_nonjson"), (401, "http_401"), (429, "http_429"),
                                 (503, "http_503"), (302, "http_redirect")]:
            with self.subTest(status=status):
                await self.check(response=httpx.Response(
                    status, headers={"content-type": "text/html", "location": "https://example.invalid/PRIVATE_PAYLOAD"},
                    text="PRIVATE_PAYLOAD " + TOKEN,
                ), expected=expected, status=status)
        await self.check(response=httpx.Response(403, json={"errorcode": "accessexception"}),
                         expected="http_403", status=403)

    async def test_moodle_error_and_invalid_json(self):
        for code, expected in [("invalidtoken", "invalid_token"), ("accessexception", "service_access_denied"),
                               ("identityconflict", "identity_review"), ("notready", "course_not_ready"),
                               ("PRIVATE_PAYLOAD", "moodle_rejected")]:
            with self.subTest(expected=expected):
                await self.check(response=httpx.Response(200, json={"errorcode": code, "message": TOKEN}),
                                 expected=expected, status=200)
        await self.check(response=httpx.Response(200, text="PRIVATE_PAYLOAD"), expected="invalid_json", status=200)
        await self.check(response=httpx.Response(200, json=["PRIVATE_PAYLOAD"]), expected="invalid_shape", status=200)

    async def test_network_failures(self):
        await self.check(error=httpx.ConnectError, expected="connection_error")
        await self.check(error=httpx.ReadTimeout, expected="timeout")


if __name__ == "__main__":
    unittest.main()
