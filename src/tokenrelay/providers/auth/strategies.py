import os
import time

from tokenrelay.core.providers import ProviderAuthConfig


class ProviderAuth:
    def __init__(self, config: ProviderAuthConfig) -> None:
        self.config = config
        self._access_token: str | None = None
        self._expires_at = 0.0

    def headers(self) -> dict[str, str]:
        auth_type = self.config.type
        if auth_type == "none":
            return {}
        if auth_type in {"api_key_header", "bearer"}:
            if not self.config.env:
                raise ValueError(f"auth env is required for {auth_type}")
            value = os.getenv(self.config.env)
            if not value:
                raise RuntimeError(f"Environment variable {self.config.env} is not set")
            if auth_type == "bearer":
                return {"Authorization": f"Bearer {value}"}
            return {"X-API-Key": value}
        raise ValueError(f"Unsupported auth type: {auth_type}")

    async def oauth_headers(self) -> dict[str, str]:
        if self.config.type != "oauth2_client_credentials":
            return self.headers()
        if time.time() < self._expires_at and self._access_token:
            return {"Authorization": f"Bearer {self._access_token}"}

        if (
            not self.config.token_url
            or not self.config.client_id_env
            or not self.config.client_secret_env
        ):
            raise ValueError("OAuth2 token_url and client env variables are required")
        client_id = os.getenv(self.config.client_id_env)
        client_secret = os.getenv(self.config.client_secret_env)
        if not client_id or not client_secret:
            raise RuntimeError("OAuth2 client credentials environment variables are not set")

        import httpx

        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                self.config.token_url,
                data={"grant_type": "client_credentials"},
                auth=(client_id, client_secret),
            )
            response.raise_for_status()
            payload = response.json()
        token = payload.get("access_token")
        if not isinstance(token, str):
            raise TypeError("OAuth2 response did not contain an access_token")
        expires_in = payload.get("expires_in", 3600)
        self._access_token = token
        self._expires_at = time.time() + max(float(expires_in) - 30, 1)
        return {"Authorization": f"Bearer {token}"}
