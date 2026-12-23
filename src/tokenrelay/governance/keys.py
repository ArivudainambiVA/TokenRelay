import hashlib


class VirtualKeyRegistry:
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
        tenant_id = self._keys.get(digest)
        if tenant_id is not None:
            return tenant_id
        return None

    def model_allowed(self, tenant_id: str, model: str) -> bool:
        allowlist = self._tenants.get(tenant_id)
        if allowlist is None:
            return True
        return model in allowlist.split(",") if allowlist else True
