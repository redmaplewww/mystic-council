"""全局配置：环境变量 / .env 读取，支持 LLM 配置档案（configs/llm_profiles.json）。

优先级：显式环境变量 > LLM 档案（MYSTIC_LLM_PROFILE 选择）> 内置默认。
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, AliasChoices
from pydantic_settings import BaseSettings, SettingsConfigDict

PROFILE_FILE = Path(__file__).parent.parent.parent / "configs" / "llm_profiles.json"

# 这些模型不接受自定义 temperature（新一代推理系），调用时不传该参数
_NO_TEMPERATURE_PREFIXES = ("gpt-5", "gpt-6", "gpt-7", "gpt-8", "gpt-9", "o1", "o3", "o4")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # LLM（OpenAI 兼容接口）
    deepseek_api_key: str = Field(
        default="", validation_alias=AliasChoices("deepseek_api_key", "DEEPSEEK_API_KEY",
                                                  "llm_api_key", "LLM_API_KEY", "MYSTIC_API_KEY")
    )
    llm_base_url: str = Field(
        default="https://api.deepseek.com/v1",
        validation_alias=AliasChoices("llm_base_url", "LLM_BASE_URL"),
    )
    llm_model: str = Field(
        default="deepseek-chat", validation_alias=AliasChoices("llm_model", "LLM_MODEL")
    )
    llm_model_reasoner: str = Field(
        default="deepseek-reasoner",
        validation_alias=AliasChoices("llm_model_reasoner", "LLM_MODEL_REASONER"),
    )
    llm_profile: str = Field(
        default="", validation_alias=AliasChoices("llm_profile", "MYSTIC_LLM_PROFILE")
    )

    # 议会运行参数
    max_rounds: int = Field(default=2, validation_alias=AliasChoices("max_rounds", "MYSTIC_MAX_ROUNDS"))
    max_schools: int = Field(default=24, validation_alias=AliasChoices("max_schools", "MYSTIC_MAX_SCHOOLS"))
    max_concurrency: int = Field(
        default=8, validation_alias=AliasChoices("max_concurrency", "MYSTIC_MAX_CONCURRENCY")
    )
    fake_llm: bool = Field(default=False, validation_alias=AliasChoices("fake_llm", "MYSTIC_FAKE_LLM"))

    @property
    def has_api_key(self) -> bool:
        return bool(self.deepseek_api_key.strip())

    @property
    def no_temperature(self) -> bool:
        """该模型是否不接受 temperature 参数。"""
        m = (self.llm_model or "").lower()
        return m.startswith(_NO_TEMPERATURE_PREFIXES)


def _apply_profile(s: Settings) -> Settings:
    """用档案值填充未被显式设置的字段（显式 env 优先）。"""
    if not s.llm_profile or not PROFILE_FILE.exists():
        return s
    import json

    try:
        prof = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))["profiles"][s.llm_profile]
    except Exception:
        return s
    explicit = s.model_fields_set
    mapping = {
        "base_url": "llm_base_url", "model": "llm_model",
        "model_reasoner": "llm_model_reasoner", "api_key": "deepseek_api_key",
    }
    for key, attr in mapping.items():
        if key in prof and prof[key] and attr not in explicit:
            setattr(s, attr, prof[key])
    return s


@lru_cache
def get_settings() -> Settings:
    return _apply_profile(Settings())
