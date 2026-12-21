from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://postgres:postgres@localhost:5432/twiggy"
    jwt_secret: str = "change-me"
    mcp_bearer_pepper: str = "change-me-pepper"
    confirmation_ttl_seconds: int = 600
    high_value_order_threshold: int = 2000


settings = Settings()
