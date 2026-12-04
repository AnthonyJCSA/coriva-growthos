from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import field_validator

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    app_api_key: str = ''
    database_url: str = 'sqlite:///./data/growthos.db'
    app_cors_origins: str = 'http://localhost:5173,http://127.0.0.1:5173,http://localhost:3078'
    ai_provider: str = 'rules'  # rules | ollama | openai
    ollama_url: str = 'http://localhost:11434'
    ollama_model: str = 'qwen2.5:3b'
    openai_api_key: str = ''
    openai_model: str = 'gpt-4.1-mini'
    meta_token: str = ''
    meta_ad_account_id: str = ''
    meta_graph_version: str = 'v27.0'
    whatsapp_token: str = ''
    whatsapp_phone_number_id: str = ''
    whatsapp_verify_token: str = ''
    whatsapp_app_secret: str = ''
    whatsapp_auto_reply: bool = False
    google_ads_developer_token: str = ''
    google_ads_customer_id: str = ''
    google_ads_client_id: str = ''
    google_ads_client_secret: str = ''
    google_ads_refresh_token: str = ''
    google_ads_api_version: str = 'v26'
    google_calendar_service_account_file: str = ''
    google_calendar_id: str = ''
    # Dedicated GrowthOS OAuth connection: do not reuse Google Ads tokens.
    google_calendar_oauth_client_id: str = ''
    google_calendar_oauth_client_secret: str = ''
    google_calendar_oauth_redirect_uri: str = 'http://localhost:8078/api/wa-web/calendar/oauth/callback'
    google_calendar_encryption_key: str = ''
    media_dir: str = './media'
    scheduler_enabled: bool = False
    brave_search_api_key: str = ""
    meta_page_id: str = ""
    meta_page_access_token: str = ""
    max_ad_daily_budget: float = 50.0
    public_landing_url: str = ""
    worker_poll_seconds: int = 8
    public_form_enabled: bool = False
    # V3 optional connectivity and outbound safety (disabled unless explicitly enabled)
    video_factory_url: str = ''
    video_factory_api_key: str = ''
    video_factory_create_path: str = '/api/integrations/growthos/jobs'
    video_factory_status_path: str = '/api/integrations/growthos/jobs/{job_id}'
    social_event_secret: str = ''
    smtp_host: str = ''
    smtp_port: int = 587
    smtp_username: str = ''
    smtp_password: str = ''
    smtp_from: str = ''
    email_outbound_enabled: bool = False
    email_daily_limit: int = 20
    email_public_base_url: str = ''
    wa_web_enabled: bool = False
    wa_web_bridge_url: str = 'http://wa-web:3099'
    wa_web_bridge_secret: str = ''
    openai_compatible_base_url: str = ''
    openai_compatible_api_key: str = ''
    openai_compatible_model: str = ''
    # MicroLab: bank account details stay in local .env, never in approved RAG or Git.
    microlab_payment_instructions_enabled: bool = False
    microlab_interbank_account: str = ''
    microlab_interbank_cci: str = ''

    @field_validator('ai_provider')
    @classmethod
    def validate_provider(cls,v):
        if v not in {'rules','ollama','openai','compatible'}: raise ValueError('AI_PROVIDER debe ser rules, ollama, openai o compatible')
        return v

@lru_cache
def settings():
    return Settings()
