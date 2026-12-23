from typing import Literal
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    # App settings
    secret_key: str
    algorithm:str

    # Local Database settings
    database_url: str = "sqlite:///./mombasa_odms.db"

    # Notification Settings
    at_api_key:str = ""
    at_app_name:str = ""
    at_username: str = ""
    at_sender_id: str = ""
    at_environment: Literal["sandbox", "production"] = "sandbox"

    # Daraja (Safaricom M-Pesa) settings
    daraja_consumer_key: str = ""
    daraja_consumer_secret: str = ""
    daraja_passkey: str = ""
    daraja_shortcode: str = ""
    daraja_callback_url: str = ""
    daraja_environment: Literal["sandbox", "production"] = "sandbox"
    daraja_transaction_type: Literal[
        "CustomerPayBillOnline", "CustomerBuyGoodsOnline"
    ] = "CustomerPayBillOnline"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
