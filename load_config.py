from typing import Final

from pydantic import BaseModel, Field
from pydantic_yaml import parse_yaml_raw_as

DEFAULT_SESSION_NAME: Final[str] = 'ngrok_session'


class TelegramConfig(BaseModel):
    bot_token: str
    allowed_chat_ids: list[int] = Field(default_factory=list)


class Config(BaseModel):
    telegram: TelegramConfig
    auto_start_endpoints: bool = True
    # tmux session name (for session that runs the Ngrok endpoints)
    session_name: str = DEFAULT_SESSION_NAME


def load_config(config_path: str = 'config.yml') -> Config:
    with open(config_path, 'r') as config_file_obj:
        raw_data = config_file_obj.read()
        yaml_config = parse_yaml_raw_as(Config, raw_data)
        return yaml_config
