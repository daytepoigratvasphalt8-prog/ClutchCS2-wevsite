from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv(env_path: Path) -> None:
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


@dataclass
class Settings:
    host: str = "0.0.0.0"
    port: int = 8080
    db_path: str = "./data/clutch_web.db"
    direct_db_path: str = ""
    jwt_secret: str = ""
    token_ttl_hours: int = 168
    admin_username: str = ""
    admin_password: str = ""
    sync_key: str = ""
    public_read: bool = False
    cors_origins: list[str] = field(default_factory=lambda: ["*"])
    max_upload_mb: int = 32
    serve_frontend_dir: str = ""

    @property
    def is_direct_mode(self) -> bool:
        return bool(self.direct_db_path.strip())

    @classmethod
    def from_env(cls, env_file: str | None = None) -> "Settings":
        if env_file:
            _load_dotenv(Path(env_file))
        else:
            _load_dotenv(Path.cwd() / ".env")
            _load_dotenv(Path(__file__).resolve().parent.parent / ".env")

        origins_raw = os.getenv(
            "CLUTCH_CORS_ORIGINS",
            "https://daytepoigratvasphalt8-prog.github.io,http://localhost:8080,http://127.0.0.1:8080",
        )
        origins = [o.strip().rstrip("/") for o in origins_raw.split(",") if o.strip()]

        jwt_secret = os.getenv("CLUTCH_JWT_SECRET", "").strip()
        if not jwt_secret:
            jwt_secret = secrets.token_hex(32)

        return cls(
            host=os.getenv("CLUTCH_HOST", "0.0.0.0"),
            port=int(os.getenv("PORT", os.getenv("CLUTCH_PORT", "8080"))),
            db_path=os.getenv("CLUTCH_DB_PATH", "./data/clutch_web.db"),
            direct_db_path=os.getenv("CLUTCH_DIRECT_DB_PATH", ""),
            jwt_secret=jwt_secret,
            token_ttl_hours=int(os.getenv("CLUTCH_TOKEN_TTL_HOURS", "168")),
            admin_username=os.getenv("CLUTCH_ADMIN_USER", "").strip(),
            admin_password=os.getenv("CLUTCH_ADMIN_PASSWORD", "").strip(),
            sync_key=os.getenv("CLUTCH_SYNC_KEY", "").strip(),
            public_read=os.getenv("CLUTCH_PUBLIC_READ", "false").lower() in ("1", "true", "yes"),
            cors_origins=origins,
            max_upload_mb=int(os.getenv("CLUTCH_MAX_UPLOAD_MB", "32")),
            serve_frontend_dir=os.getenv("CLUTCH_FRONTEND_DIR", "").strip(),
        )
