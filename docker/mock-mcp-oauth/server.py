"""Local OAuth-protected MCP server with a single ping tool."""

import asyncio
import os

import uvicorn
from fastmcp import FastMCP
from fastmcp.server.auth.providers import in_memory
from mcp.server.auth.settings import ClientRegistrationOptions
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import AnyUrl

ISSUER = "https://localhost:8445/"
CLIENT_ID = "fred-mock-mcp-oauth"


class MockOAuthProvider(in_memory.InMemoryOAuthProvider):
    async def exchange_refresh_token(self, client, refresh_token, scopes):
        token = await super().exchange_refresh_token(client, refresh_token, scopes)
        print("OAuth Ping: refresh token exchanged", flush=True)
        return token


async def main():
    # Keep the renewal path quick to verify in the browser.
    in_memory.DEFAULT_ACCESS_TOKEN_EXPIRY_SECONDS = 60
    provider = MockOAuthProvider(
        base_url=ISSUER,
        required_scopes=["read"],
        client_registration_options=ClientRegistrationOptions(
            valid_scopes=["read", "offline_access"],
        ),
    )
    await provider.register_client(
        OAuthClientInformationFull(
            client_id=CLIENT_ID,
            redirect_uris=[AnyUrl(os.environ["MOCK_MCP_OAUTH_CALLBACK_URL"])],
            token_endpoint_auth_method="none",
            grant_types=["authorization_code", "refresh_token"],
            scope="read offline_access",
        )
    )
    mcp = FastMCP("OAuth Ping", auth=provider)

    @mcp.tool
    def oauth_ping() -> str:
        """Verify the connection to the local OAuth MCP server."""
        return "mcp-oauth-pong"

    await uvicorn.Server(
        uvicorn.Config(
            mcp.http_app(path="/mcp", stateless_http=True),
            host="0.0.0.0",
            port=8445,
            ssl_certfile="/tls/server.pem",
            access_log=False,
        )
    ).serve()


if __name__ == "__main__":
    asyncio.run(main())
