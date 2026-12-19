"""Exercise the standalone mock with the dependencies in its Docker image."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx2
import server

CALLBACK = "http://localhost:5173/fred/agents/v2/agents/mcp-oauth/callback"


async def client() -> httpx2.AsyncClient:
    mcp = await server.mock_server()
    app = mcp.http_app(path="/mcp", stateless_http=True)
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url=server.ISSUER
    )


class OAuthPingTests(IsolatedAsyncioTestCase):
    async def test_registration_and_login_after_restart(self):
        directory = self.enterContext(TemporaryDirectory())
        registry = Path(directory) / "clients.jsonl"
        self.enterContext(
            patch.dict(
                os.environ,
                MOCK_MCP_OAUTH_CALLBACK_URL=CALLBACK,
                MOCK_MCP_OAUTH_REGISTRY=str(registry),
            )
        )
        self.enterContext(patch.object(server, "MAX_CLIENTS", 3))
        async with await client() as http:
            metadata = (
                await http.get("/.well-known/oauth-authorization-server")
            ).json()
            self.assertEqual(
                metadata["token_endpoint_auth_methods_supported"], ["none"]
            )
            self.assertTrue(metadata["authorization_response_iss_parameter_supported"])
            endpoint = metadata["registration_endpoint"]
            request = {
                "redirect_uris": [CALLBACK],
                "grant_types": ["authorization_code", "refresh_token"],
                "response_types": ["code"],
                "token_endpoint_auth_method": "none",
                "scope": "read offline_access",
            }
            bad = await http.post(
                endpoint, json={**request, "redirect_uris": [CALLBACK + "/other"]}
            )
            self.assertEqual(bad.status_code, 400)
            self.assertEqual(bad.json()["error"], "invalid_redirect_uri")
            for _ in range(2):
                registration = await http.post(endpoint, json=request)
                self.assertEqual(registration.status_code, 201)
                self.assertFalse(registration.json().get("client_secret"))
            dynamic_id = registration.json()["client_id"]
            self.assertNotEqual(dynamic_id, server.CLIENT_ID)

        alternate = CALLBACK.replace(":5173/", ":5174/")
        with patch.dict(os.environ, MOCK_MCP_OAUTH_CALLBACK_URL=alternate):
            async with await client() as http:
                registration = await http.post(
                    endpoint, json={**request, "redirect_uris": [alternate]}
                )
                self.assertEqual(registration.status_code, 201)
                other_id = registration.json()["client_id"]
                self.assertEqual(len(registry.read_text().splitlines()), 2)

        provider = server.MockOAuthProvider()
        await provider.restore_clients()
        self.assertIsNone(await provider.get_client(other_id))

        async with await client() as http:
            for client_id in (server.CLIENT_ID, dynamic_id):
                response = await http.get(
                    metadata["authorization_endpoint"],
                    params={
                        "response_type": "code",
                        "client_id": client_id,
                        "redirect_uri": CALLBACK,
                        "state": "test-state",
                        "code_challenge": "a" * 43,
                        "code_challenge_method": "S256",
                        "scope": "read",
                        "resource": server.ISSUER + "mcp",
                    },
                )
                self.assertTrue(response.is_redirect)
                self.assertEqual(urlsplit(response.headers["location"]).path, "/login")
