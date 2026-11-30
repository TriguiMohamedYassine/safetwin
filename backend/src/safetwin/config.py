from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SAFETWIN_", env_file=".env", extra="ignore"
    )

    database_url: SecretStr | None = None
    demo_logs_enabled: bool = False
    groq_api_key: SecretStr | None = Field(default=None, validation_alias="GROQ_API_KEY")
    agent_mode: str = "groq"
    groq_model: str = "openai/gpt-oss-120b"
    agent_min_interval_s: float = 2.0
    incident_window_s: int = 300
    model_dir: Path = Path("artifacts")
    state_file: Path = Path(".data/safetwin.sqlite3")
    policies_file: Path = Path(__file__).resolve().parents[2] / "policies.yaml"
    supervisor_token: SecretStr | None = None
    mqtt_host: str | None = None
    mqtt_port: int = 1883
    mqtt_username: str | None = None
    mqtt_password: SecretStr | None = None
    contract_manifest: Path | None = None
    groq_api_key_predictive: SecretStr | None = Field(default=None, validation_alias="GROQ_API_KEY_PREDICTIVE")
    groq_api_key_reactive: SecretStr | None = Field(default=None, validation_alias="GROQ_API_KEY_REACTIVE")
    contracts_dir: Path = Path(__file__).resolve().parents[3] / "shared_contracts"
    gateway_dir: Path = Path(__file__).resolve().parents[3] / "edge_gateway"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:8443"])

    # Presence alone does not establish schema compatibility. Enable only after
    # the real schema 1.2 adapters and compatibility tests have been implemented.
    @property
    def integration_status(self) -> dict[str, object]:
        return {
            "required_schema_version": "1.2",
            "shared_contracts_present": self.contracts_dir.is_dir(),
            "edge_gateway_present": self.gateway_dir.is_dir(),
            "mqtt_ingestion_enabled": False,
            "status": "pending_contract_integration",
        }
