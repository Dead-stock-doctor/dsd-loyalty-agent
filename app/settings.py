"""Settings for loyalty_agent, read from the environment (see .env.example)."""
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from dsd_common.secrets import load_key_vault

load_key_vault()  # D52: secrets from Azure Key Vault when AZURE_KEYVAULT_URL is set, else .env


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    env: str = "dev"
    log_level: str = "INFO"
    azure_openai_endpoint: str = ""
    azure_openai_api_key: str = ""
    azure_openai_api_version: str = ""
    azure_openai_chat_mini: str = "gpt-4.1-mini"
    agent_temperature: float = 0.2
    simulator_url: str = "http://simulator:8004"  # segments and partners (D46)
    memory_url: str = "http://memory:8005"  # shelf sell-through rates (st: keys); empty: off
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    @field_validator("azure_openai_endpoint")
    @classmethod
    def _resource_url(cls, v: str) -> str:
        """LangChain wants the bare resource URL; accept the portal's '.../openai/v1' form too."""
        u = urlsplit(v.strip())
        return f"{u.scheme}://{u.netloc}/" if u.scheme and u.netloc else v.strip()


settings = Settings()
