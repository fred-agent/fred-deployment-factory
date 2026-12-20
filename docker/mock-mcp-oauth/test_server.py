"""Exercise the standalone mock with the dependencies in its Docker image."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx2
import server

ISSUER = "http://localhost:8445/"
CALLBACK = "http://localhost:5173/fred/agents/v2/agents/mcp-oauth/callback"


async def client() -> httpx2.AsyncClient:
    app = await server.create_app()
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app),
        base_url=os.getenv("MCP_PING_BASE_URL", ISSUER),
    )


class OAuthPingTests(IsolatedAsyncioTestCase):
    async def test_discovery_behind_https_ingress(self):
        origin = "https://app-keycloak:8447"
        self.enterContext(
            patch.dict(
                os.environ,
                MCP_PING_BASE_URL=origin,
                MCP_PING_PATH="/discovery/mcp",
                MOCK_MCP_OAUTH_CALLBACK_URL=CALLBACK.replace(":5173/", ":8088/"),
            )
        )
        async with await client() as http:
            resource = await http.get(
                "/.well-known/oauth-protected-resource/discovery/mcp"
            )
            self.assertEqual(resource.json()["resource"], origin + "/discovery/mcp")
            self.assertEqual(resource.json()["authorization_servers"], [origin + "/"])
            metadata = (
                await http.get("/.well-known/oauth-authorization-server")
            ).json()
            self.assertEqual(metadata["issuer"], origin + "/")
            self.assertEqual(metadata["registration_endpoint"], origin + "/register")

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
        self.enterContext(patch.object(server, "MAX_CLIENTS", 2))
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

        alternate = CALLBACK.replace(":5173/", ":5174/")
        with patch.dict(os.environ, MOCK_MCP_OAUTH_CALLBACK_URL=alternate):
            async with await client() as http:
                registration = await http.post(
                    endpoint, json={**request, "redirect_uris": [alternate]}
                )
                self.assertEqual(registration.status_code, 201)
                other_id = registration.json()["client_id"]

        provider = server.MockOAuthProvider()
        await provider.restore_clients()
        self.assertEqual(list(provider.clients), [dynamic_id, other_id])
        self.assertIsNone(await provider.get_client(other_id))

        async with await client() as http:
            response = await http.get(
                metadata["authorization_endpoint"],
                params={
                    "response_type": "code",
                    "client_id": dynamic_id,
                    "redirect_uri": CALLBACK,
                    "state": "test-state",
                    "code_challenge": "a" * 43,
                    "code_challenge_method": "S256",
                    "scope": "read",
                    "resource": ISSUER + "mcp",
                },
            )
            self.assertTrue(response.is_redirect)
            self.assertEqual(urlsplit(response.headers["location"]).path, "/login")
