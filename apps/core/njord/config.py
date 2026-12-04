from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]
# One .env, at the repository root, whatever directory a command runs from (scripts/serve.sh runs
# from apps/core). Like db_path, a relative location would quietly pick a different file.
ENV_FILE = REPO_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NJORD_", env_file=ENV_FILE, extra="ignore")

    db_path: Path = Path("data/njord.db")
    session_ttl_hours: int = 12
    reporting_currency: str = "GBP"
    # Fetch daily exchange rates from a public service while the server runs. Off by default so
    # tests and a plain `uvicorn` never touch the network; scripts/serve.sh turns it on.
    fx_auto_fetch: bool = False
    fx_refresh_hours: int = 6
    # Reject requests whose Host header is not one of these (DNS-rebinding protection).
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]
    # Set True behind HTTPS (production). Plain-http localhost cannot use Secure cookies in Safari.
    cookie_secure: bool = False
    # Largest request bodies accepted (413 above). Uploads are statements, which are small.
    max_json_bytes: int = 1_000_000
    max_upload_bytes: int = 64_000_000
    # Built dashboard (apps/dashboard/dist). When set, the API process also serves it (one origin).
    static_dir: Path | None = None
    # Set only by the desktop app, which hands the same token to its own window: it proves a request
    # comes from that window (with loopback) for the host-only routes (njord/api/routers/host.py).
    host_token: str | None = None
    # Print the first-run setup code in the server's output. Off in the desktop app: its window gets
    # the code through /api/host/setup-code, and the output may end up in a log.
    announce_setup_code: bool = True

    @field_validator("db_path")
    @classmethod
    def _anchor_db_path(cls, value: Path) -> Path:
        """A relative path means "inside the repository", wherever the command was started.

        Otherwise running the CLI from apps/core silently creates a second, empty database.
        """
        return value if value.is_absolute() else REPO_ROOT / value


@lru_cache
def get_settings() -> Settings:
    return Settings()
