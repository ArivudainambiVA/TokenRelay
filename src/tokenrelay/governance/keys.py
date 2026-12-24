import hashlib

from tokenrelay.core.governance import Principal, parse_allowlist


class VirtualKeyRegistry:
    """In-memory key store for local development, filled from settings."""

    def __init__(
        self,
        keys: dict[str, str] | None = None,
        model_allowlists: dict[str, str] | None = None,
    ) -> None:
        self._keys = {
            hashlib.sha256(secret.encode("utf-8")).hexdigest(): tenant_id
            for secret, tenant_id in (keys or {}).items()
        }
        self._tenants = model_allowlists or {}

    def authenticate(self, key: str) -> str | None:
        digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
        return self._keys.get(digest)

    def model_allowed(self, tenant_id: str, model: str) -> bool:
        return self._principal(tenant_id).allows(model)

    async def resolve(self, key: str) -> Principal | None:
        tenant_id = self.authenticate(key)
        return None if tenant_id is None else self._principal(tenant_id)

    def _principal(self, tenant_id: str) -> Principal:
        return Principal(tenant_id, parse_allowlist(self._tenants.get(tenant_id)))
