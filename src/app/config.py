

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "DataPilot"
    debug: bool = True

    # 元数据库：用户、会话、执行历史（应用账号，读写）
    meta_db_url: str = (
        
    )
    # 业务库：演示数据（只读账号）
    business_db_url: str = (
        
    )

    # 鉴权
    jwt_secret: str = "dev-secret-change-me"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720

    # 大模型（OpenAI 兼容接口）
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout: int = 60

  
    max_attempts: int = 3            
    max_rows: int = 200             
    statement_timeout_ms: int = 5000 


@lru_cache
def get_settings() -> Settings:
    return Settings()
