"""Local OAuth-protected MCP server with a single ping tool."""

import asyncio
import os
import time
from dataclasses import dataclass
from html import escape
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from string import Template
from urllib.parse import urlencode

import uvicorn
from fastmcp import FastMCP
from fastmcp.server.auth import RemoteAuthProvider
from fastmcp.server.auth.providers import in_memory
from fastmcp.server.auth.providers.jwt import JWTVerifier
from fastmcp.server.auth.redirect_validation import build_client_redirect
from mcp.server.auth.handlers.metadata import MetadataHandler
from mcp.server.auth.provider import (
    AuthorizationParams,
    AuthorizeError,
    RegistrationError,
)
from mcp.server.auth.routes import build_metadata, cors_middleware
from mcp.server.auth.settings import ClientRegistrationOptions, RevocationOptions
from mcp.shared.auth import OAuthClientInformationFull
from pydantic import AnyHttpUrl, AnyUrl
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response
from starlette.routing import Route

ISSUER = "http://localhost:8445/"
CLIENT_ID = "fred-mock-mcp-oauth"
DEMO_USERNAME = "admin"
DEMO_PASSWORD = "Azerty123_"
LOGIN_LIFETIME = 600
MAX_PENDING_LOGINS = 128
MAX_CLIENTS = 128
LOGIN_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}
LOGIN_PAGE = Template(
    Path(__file__).with_name("login.html").read_text(encoding="utf-8")
)


@dataclass(frozen=True)
class PendingLogin:
    client: OAuthClientInformationFull
    params: AuthorizationParams
    expires_at: float


class MockOAuthProvider(in_memory.InMemoryOAuthProvider):
    def __init__(self) -> None:
        super().__init__(
            base_url=ISSUER,
            required_scopes=["read"],
            client_registration_options=ClientRegistrationOptions(
                enabled=True,
                valid_scopes=["read", "offline_access"],
            ),
        )
        self.pending_logins: dict[str, PendingLogin] = {}
        self.callback = AnyUrl(os.environ["MOCK_MCP_OAUTH_CALLBACK_URL"])
        registry = os.getenv("MOCK_MCP_OAUTH_REGISTRY")
        self.registry = Path(registry) if registry else None

    def get_routes(self, mcp_path: str | None = None) -> list[Route]:
        routes = super().get_routes(mcp_path)
        # The SDK advertises only confidential methods even for a public client.
        metadata = build_metadata(
            self.base_url, None, self.client_registration_options, RevocationOptions()
        )
        metadata.token_endpoint_auth_methods_supported = ["none"]
        metadata.authorization_response_iss_parameter_supported = True
        methods = ["GET", "OPTIONS"]
        return [
            Route(
                route.path,
                cors_middleware(MetadataHandler(metadata).handle, methods),
                methods=methods,
            )
            if route.path == "/.well-known/oauth-authorization-server"
            else route
            for route in routes
        ]

    async def restore_clients(self) -> None:
        # Fred reuses the public client across mock restarts. User grants stay in memory.
        if self.registry and self.registry.is_file():
            for line in self.registry.read_text(encoding="utf-8").splitlines():
                client = OAuthClientInformationFull.model_validate_json(line)
                await super().register_client(client)

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        # A temporary change of frontend port must not discard the old registration.
        client = await super().get_client(client_id)
        if client and client.redirect_uris == [self.callback]:
            return client
        return None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        if client_info.redirect_uris != [self.callback]:
            raise RegistrationError(
                "invalid_redirect_uri", "Use the configured Fred callback."
            )
        if (
            client_info.token_endpoint_auth_method != "none"
            or client_info.client_secret
        ):
            raise RegistrationError(
                "invalid_client_metadata", "Use a public PKCE client."
            )
        await super().register_client(client_info)
        if client_info.client_id == CLIENT_ID:
            return
        # Keep the fixed client and the most recent dynamic registrations.
        if len(self.clients) > MAX_CLIENTS:
            del self.clients[next(key for key in self.clients if key != CLIENT_ID)]
        if self.registry:
            fields = {
                "client_id",
                "redirect_uris",
                "token_endpoint_auth_method",
                "grant_types",
                "scope",
            }
            pending = self.registry.with_suffix(".tmp")
            with pending.open("w", encoding="utf-8") as file:
                for key, client in self.clients.items():
                    if key != CLIENT_ID:
                        file.write(client.model_dump_json(include=fields) + "\n")
            pending.replace(self.registry)
        print("OAuth Ping: public client registered", flush=True)

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        now = time.monotonic()
        self.pending_logins = {
            request_id: login
            for request_id, login in self.pending_logins.items()
            if login.expires_at > now
        }
        if len(self.pending_logins) >= MAX_PENDING_LOGINS:
            raise AuthorizeError("temporarily_unavailable", "Too many pending logins.")

        request_id = token_urlsafe(32)
        self.pending_logins[request_id] = PendingLogin(
            client, params, now + LOGIN_LIFETIME
        )
        return f"{ISSUER}login?{urlencode({'request_id': request_id})}"

    async def complete_login(self, request_id: str) -> str:
        # Keep the redirect, state and PKCE parameters validated by /authorize.
        pending = self.pending_logins.pop(request_id)
        redirect = await super().authorize(pending.client, pending.params)
        return build_client_redirect(redirect, {}, iss=ISSUER)

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        token = await super().exchange_refresh_token(client, refresh_token, scopes)
        print("OAuth Ping: refresh token exchanged", flush=True)
        return token


def login_page(
    request_id: str = "", error: str = "", *, status_code: int = 200
) -> HTMLResponse:
    return HTMLResponse(
        LOGIN_PAGE.substitute(
            request_id=escape(request_id),
            username=escape(DEMO_USERNAME),
            password=escape(DEMO_PASSWORD),
            error=escape(error),
            error_hidden="" if error else "hidden",
            form_hidden="" if request_id else "hidden",
        ),
        status_code=status_code,
        headers=LOGIN_HEADERS,
    )


def add_login_route(mcp: FastMCP, provider: MockOAuthProvider) -> None:
    @mcp.custom_route("/login", methods=["GET", "POST"], include_in_schema=False)
    async def login(request: Request) -> Response:
        data = (
            await request.form() if request.method == "POST" else request.query_params
        )
        request_id = str(data.get("request_id", ""))
        pending = provider.pending_logins.get(request_id)
        if pending is None or pending.expires_at <= time.monotonic():
            return login_page(
                error="This request has expired. Start a new connection from Fred.",
                status_code=400,
            )
        if request.method == "GET":
            return login_page(request_id)

        username = str(data.get("username", "")).encode()
        password = str(data.get("password", "")).encode()
        if not (
            compare_digest(username, DEMO_USERNAME.encode())
            and compare_digest(password, DEMO_PASSWORD.encode())
        ):
            return login_page(
                request_id, "The username or password is incorrect.", status_code=401
            )

        return RedirectResponse(
            await provider.complete_login(request_id),
            status_code=303,
            headers=LOGIN_HEADERS,
        )


async def mock_server() -> FastMCP:
    # Keep the renewal path quick to verify in the browser.
    in_memory.DEFAULT_ACCESS_TOKEN_EXPIRY_SECONDS = 60
    provider = MockOAuthProvider()
    await provider.register_client(
        OAuthClientInformationFull(
            client_id=CLIENT_ID,
            redirect_uris=[provider.callback],
            token_endpoint_auth_method="none",
            grant_types=["authorization_code", "refresh_token"],
            scope="read offline_access",
        )
    )
    await provider.restore_clients()
    mcp = FastMCP("OAuth Ping", auth=provider)
    add_login_route(mcp, provider)
    return mcp


def keycloak_server(issuer: str) -> FastMCP:
    base_url = os.environ["MCP_PING_BASE_URL"].rstrip("/")
    provider = RemoteAuthProvider(
        token_verifier=JWTVerifier(
            jwks_uri=os.environ["MCP_PING_JWKS_URL"],
            issuer=issuer,
            audience=f"{base_url}/mcp",
            required_scopes=["read"],
        ),
        authorization_servers=[AnyHttpUrl(issuer)],
        base_url=base_url,
        resource_name="OAuth Ping",
    )
    return FastMCP("OAuth Ping", auth=provider)


async def main() -> None:
    issuer = os.getenv("MCP_PING_KEYCLOAK_ISSUER")
    mcp = keycloak_server(issuer) if issuer else await mock_server()

    @mcp.tool
    def oauth_ping() -> str:
        """Verify the connection to the local OAuth MCP server."""
        return "mcp-oauth-pong"

    await uvicorn.Server(
        uvicorn.Config(
            mcp.http_app(path="/mcp", stateless_http=True),
            host="0.0.0.0",
            port=8445,
            access_log=False,
        )
    ).serve()


if __name__ == "__main__":
    asyncio.run(main())
