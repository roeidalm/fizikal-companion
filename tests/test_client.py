from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from holmes_companion.client import (
    API_BASE,
    MAX_RESPONSE_BYTES,
    AuthenticationRequired,
    FizikalClient,
    InvalidResponse,
    ProviderError,
    Request,
    Response,
    TransportError,
    UpstreamAccessDenied,
    UrllibTransport,
)


class FakeTransport:
    def __init__(self, response: Response) -> None:
        self.response = response
        self.requests: list[Request] = []

    def send(self, request: Request) -> Response:
        self.requests.append(request)
        return self.response


class ClientTests(unittest.TestCase):
    def test_observed_edge_block_pauses_all_later_reads(self) -> None:
        fixture = Path(__file__).parent / "fixtures/cloudflare_1010.json"
        transport = FakeTransport(Response(403, fixture.read_bytes()))
        client = FizikalClient(transport=transport, access_token="test-token")
        with self.assertRaises(UpstreamAccessDenied) as first:
            client.languages()
        self.assertEqual(first.exception.status, 403)
        self.assertFalse(first.exception.retryable)
        self.assertTrue(client.blocked)
        with self.assertRaises(UpstreamAccessDenied):
            client.languages()
        with self.assertRaises(UpstreamAccessDenied):
            client.profile()
        self.assertEqual(len(transport.requests), 1)

    def test_profile_without_session_does_not_make_a_request(self) -> None:
        transport = FakeTransport(Response(200, b"{}"))
        with self.assertRaises(AuthenticationRequired):
            FizikalClient(transport=transport).profile()
        self.assertEqual(transport.requests, [])

    def test_public_read_does_not_disclose_session_token(self) -> None:
        transport = FakeTransport(Response(200, b'{"success":true,"data":[]}'))
        client = FizikalClient(transport=transport, access_token="private-test-token")
        client.languages()
        self.assertEqual(transport.requests[0].url, API_BASE + "/login/languages")
        self.assertNotIn("Authorization", transport.requests[0].headers)

    def test_profile_uses_current_account_route_and_sanitized_repr(self) -> None:
        payload = {"success": True, "data": {"example": "fixture"}}
        transport = FakeTransport(Response(200, json.dumps(payload).encode()))
        client = FizikalClient(transport=transport, access_token="private-test-token")
        self.assertEqual(client.profile(), payload)
        request = transport.requests[0]
        self.assertEqual(request.url, API_BASE + "/customer/personalDetails/view")
        self.assertEqual(request.headers["Authorization"], "Bearer private-test-token")
        self.assertNotIn("private-test-token", repr(request))
        self.assertNotIn("private-test-token", repr(client))

    def test_expired_session_never_requests_sms_or_refresh(self) -> None:
        transport = FakeTransport(Response(401, b'{"message":"expired"}'))
        with self.assertRaises(AuthenticationRequired):
            FizikalClient(transport=transport, access_token="expired-test-token").profile()
        self.assertEqual(len(transport.requests), 1)

    def test_error_does_not_echo_upstream_secrets(self) -> None:
        transport = FakeTransport(Response(500, b'{"message":"private-test-token"}'))
        with self.assertRaises(ProviderError) as error:
            FizikalClient(transport=transport).languages()
        self.assertNotIn("private-test-token", str(error.exception))
        self.assertEqual(len(transport.requests), 1)

    def test_success_envelope_can_reject_an_operation(self) -> None:
        transport = FakeTransport(Response(200, b'{"success":false,"data":null}'))
        with self.assertRaises(ProviderError):
            FizikalClient(transport=transport).languages()

    def test_non_json_success_is_not_treated_as_usable_data(self) -> None:
        transport = FakeTransport(Response(200, b"<html>challenge</html>"))
        with self.assertRaises(InvalidResponse):
            FizikalClient(transport=transport).languages()

    def test_header_injection_is_rejected_before_network(self) -> None:
        with self.assertRaises(ValueError):
            FizikalClient(access_token="test-token\r\nInjected: header")

    def test_transport_failure_is_sanitized(self) -> None:
        with patch("urllib.request.OpenerDirector.open", side_effect=OSError("secret proxy")):
            with self.assertRaises(TransportError) as error:
                UrllibTransport().send(Request(API_BASE + "/login/languages", {}))
        self.assertNotIn("secret proxy", str(error.exception))

    def test_transport_response_size_is_bounded(self) -> None:
        class OversizedResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return None

            def read(self, limit):
                self.limit = limit
                return b"x" * limit

        native_response = OversizedResponse()
        with patch("urllib.request.OpenerDirector.open", return_value=native_response):
            with self.assertRaises(InvalidResponse):
                UrllibTransport().send(Request(API_BASE + "/login/languages", {}))
        self.assertEqual(native_response.limit, MAX_RESPONSE_BYTES + 1)


if __name__ == "__main__":
    unittest.main()
