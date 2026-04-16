import logging
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

_BACKEND_DIR = Path(__file__).resolve().parent
_ROOT_DIR = _BACKEND_DIR.parent
_DEFAULT_ENVIRONMENT = "development"
_DEFAULT_RETRY_STATUS_CODES = (429, 500, 502, 503, 504)


def _resolve_environment() -> str:
    raw = os.getenv("TRANSPORTAI_ENV") or os.getenv("APP_ENV") or os.getenv("ENV")
    if not raw:
        base_env_path = _BACKEND_DIR / ".env"
        if base_env_path.is_file():
            base_values = dotenv_values(base_env_path)
            raw = (
                base_values.get("TRANSPORTAI_ENV")
                or base_values.get("APP_ENV")
                or base_values.get("ENV")
            )
    if not raw:
        raw = _DEFAULT_ENVIRONMENT
    return str(raw).strip().lower() or _DEFAULT_ENVIRONMENT


def _resolve_config_path(raw_path: str) -> Path:
    candidate = Path(raw_path).expanduser()
    if candidate.is_absolute():
        return candidate
    return (_ROOT_DIR / candidate).resolve()


def _load_config_map() -> tuple[str, tuple[str, ...], dict[str, str]]:
    environment = _resolve_environment()
    merged: dict[str, str] = {}
    loaded_files: list[str] = []

    candidate_files = [
        _BACKEND_DIR / ".env",
        _BACKEND_DIR / f".env.{environment}",
    ]

    custom_config = os.getenv("TRANSPORTAI_CONFIG_FILE")
    if custom_config:
        candidate_files.append(_resolve_config_path(custom_config))

    seen: set[Path] = set()
    for path in candidate_files:
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        merged.update(
            {
                key: value
                for key, value in dotenv_values(path).items()
                if value is not None
            }
        )
        loaded_files.append(str(path))

    # OS env vars always win over file-based config.
    merged.update({key: value for key, value in os.environ.items() if value is not None})
    return environment, tuple(loaded_files), merged


_ENVIRONMENT, _LOADED_CONFIG_FILES, _CONFIG = _load_config_map()


def _get_str(name: str, default: str = "") -> str:
    value = _CONFIG.get(name)
    if value is None:
        return default
    return str(value)


def _get_int(name: str, default: int) -> int:
    value = _CONFIG.get(name)
    if value in (None, ""):
        return default
    return int(str(value))


def _get_float(name: str, default: float) -> float:
    value = _CONFIG.get(name)
    if value in (None, ""):
        return default
    return float(str(value))


def _get_bool(name: str, default: bool) -> bool:
    value = _CONFIG.get(name)
    if value in (None, ""):
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _get_tuple_of_ints(name: str, default: tuple[int, ...]) -> tuple[int, ...]:
    value = _CONFIG.get(name)
    if value in (None, ""):
        return default
    return tuple(int(part.strip()) for part in str(value).split(",") if part.strip())


def _log_level_name(level_name: str) -> int:
    return getattr(logging, str(level_name).upper(), logging.INFO)


@dataclass(frozen=True)
class RuntimeConfig:
    environment: str
    root_dir: Path
    backend_dir: Path
    loaded_files: tuple[str, ...]
    custom_config_file: str


@dataclass(frozen=True)
class AppConfig:
    name: str
    version: str


@dataclass(frozen=True)
class ApiConfig:
    host: str
    port: int


@dataclass(frozen=True)
class LoggingConfig:
    level: str
    fmt: str


@dataclass(frozen=True)
class DatabaseConfig:
    user: str
    password: str
    dsn: str
    connect_string: str
    host: str
    port: int
    service_name: str
    cloudconfig_zip: str
    config_dir: str
    wallet_location: str
    wallet_password: str
    pool_min: int
    pool_max: int
    pool_increment: int
    statement_cache_size: int

    @property
    def resolved_dsn(self) -> str:
        if self.connect_string:
            return self.connect_string
        if self.host and self.service_name:
            return f"{self.host}:{self.port}/{self.service_name}"
        return self.dsn

    @property
    def uses_easy_connect(self) -> bool:
        return self.resolved_dsn != self.dsn


@dataclass(frozen=True)
class LlmConfig:
    provider: str
    model: str
    temperature: float
    max_tokens: int
    answer_max_tokens: int
    sql_cache_ttl_seconds: int
    hybrid_intent_enabled: bool
    hybrid_intent_confidence_threshold: float
    oci_compartment_id: str
    oci_endpoint: str
    oci_auth_type: str
    oci_config_file: str
    oci_config_profile: str
    oci_region: str


@dataclass(frozen=True)
class DataConfig:
    source_url: str
    source_format: str
    from_year: int
    rapidrail_od_url_template: str
    rapidrail_od_chunk_size: int
    rapidrail_od_batch_size: int
    request_timeout_seconds: int
    max_retries: int
    backoff_factor: float
    retry_status_codes: tuple[int, ...]
    batch_size: int


@dataclass(frozen=True)
class Settings:
    runtime: RuntimeConfig
    app: AppConfig
    api: ApiConfig
    logging: LoggingConfig
    database: DatabaseConfig
    llm: LlmConfig
    data: DataConfig


def _build_settings() -> Settings:
    return Settings(
        runtime=RuntimeConfig(
            environment=_ENVIRONMENT,
            root_dir=_ROOT_DIR,
            backend_dir=_BACKEND_DIR,
            loaded_files=_LOADED_CONFIG_FILES,
            custom_config_file=_get_str("TRANSPORTAI_CONFIG_FILE", ""),
        ),
        app=AppConfig(
            name=_get_str("APP_NAME", "TransitGPT Malaysia API"),
            version=_get_str("APP_VERSION", "0.1.0"),
        ),
        api=ApiConfig(
            host=_get_str("API_HOST", "0.0.0.0"),
            port=_get_int("API_PORT", 9000),
        ),
        logging=LoggingConfig(
            level=_get_str("LOG_LEVEL", "INFO"),
            fmt=_get_str(
                "LOG_FORMAT",
                "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            ),
        ),
        database=DatabaseConfig(
            user=_get_str("ORACLE_USER", "HKTR1G2"),
            password=_get_str("ORACLE_PASSWORD", ""),
            dsn=_get_str("ORACLE_DSN", "hkt202602_high"),
            connect_string=_get_str("ORACLE_CONNECT_STRING", ""),
            host=_get_str("ORACLE_HOST", ""),
            port=_get_int("ORACLE_PORT", 1522),
            service_name=_get_str("ORACLE_SERVICE_NAME", ""),
            cloudconfig_zip=_get_str(
                "ORACLE_CLOUDCONFIG_ZIP", "/home/opc/wallet/Wallet_HKT202602.zip"
            ),
            config_dir=_get_str("ORACLE_CONFIG_DIR", "/home/opc/wallet"),
            wallet_location=_get_str("ORACLE_WALLET_LOCATION", "/home/opc/wallet"),
            wallet_password=_get_str("ORACLE_WALLET_PASSWORD", ""),
            pool_min=_get_int("ORACLE_POOL_MIN", 1),
            pool_max=_get_int("ORACLE_POOL_MAX", 6),
            pool_increment=_get_int("ORACLE_POOL_INCREMENT", 1),
            statement_cache_size=_get_int("ORACLE_STMT_CACHE_SIZE", 40),
        ),
        llm=LlmConfig(
            provider=_get_str("LLM_PROVIDER", "rules"),
            model=_get_str("LLM_MODEL", "cohere.command-r-08-2024"),
            temperature=_get_float("LLM_TEMPERATURE", 0.1),
            max_tokens=_get_int("LLM_MAX_TOKENS", 96),
            answer_max_tokens=_get_int("LLM_ANSWER_MAX_TOKENS", 220),
            sql_cache_ttl_seconds=_get_int("LLM_SQL_CACHE_TTL_SECONDS", 600),
            hybrid_intent_enabled=_get_bool("LLM_HYBRID_INTENT_ENABLED", False),
            hybrid_intent_confidence_threshold=_get_float(
                "LLM_HYBRID_INTENT_CONFIDENCE_THRESHOLD", 0.72
            ),
            oci_compartment_id=_get_str("OCI_GENAI_COMPARTMENT_ID", ""),
            oci_endpoint=_get_str("OCI_GENAI_ENDPOINT", ""),
            oci_auth_type=_get_str("OCI_AUTH_TYPE", "api_key"),
            oci_config_file=_get_str(
                "OCI_CONFIG_FILE", "/home/opc/.oci/config.syazwan"
            ),
            oci_config_profile=_get_str("OCI_CONFIG_PROFILE", "DEFAULT"),
            oci_region=_get_str("OCI_REGION", "us-chicago-1"),
        ),
        data=DataConfig(
            source_url=_get_str(
                "DATA_SOURCE_URL",
                "https://storage.data.gov.my/transportation/ridership_headline.csv",
            ),
            source_format=_get_str("DATA_SOURCE_FORMAT", "csv"),
            from_year=_get_int("DATA_FROM_YEAR", 2020),
            rapidrail_od_url_template=_get_str(
                "RAPIDRAIL_OD_URL_TEMPLATE",
                "https://storage.data.gov.my/transportation/rail/rapidrail_{year}_daily.csv",
            ),
            rapidrail_od_chunk_size=_get_int("RAPIDRAIL_OD_CHUNK_SIZE", 50000),
            rapidrail_od_batch_size=_get_int("RAPIDRAIL_OD_BATCH_SIZE", 500),
            request_timeout_seconds=_get_int("REQUEST_TIMEOUT_SECONDS", 30),
            max_retries=_get_int("MAX_RETRIES", 3),
            backoff_factor=_get_float("BACKOFF_FACTOR", 1.0),
            retry_status_codes=_get_tuple_of_ints(
                "RETRY_STATUS_CODES", _DEFAULT_RETRY_STATUS_CODES
            ),
            batch_size=_get_int("BATCH_SIZE", 200),
        ),
    )


settings = _build_settings()


def configure_logging(*, force: bool = False) -> None:
    logging.basicConfig(
        level=_log_level_name(settings.logging.level),
        format=settings.logging.fmt,
        force=force,
    )


# Backward-compatible aliases for modules that still import flat names.
TRANSPORTAI_ENV = settings.runtime.environment
CONFIG_FILES_LOADED = settings.runtime.loaded_files
APP_NAME = settings.app.name
APP_VERSION = settings.app.version
API_HOST = settings.api.host
API_PORT = settings.api.port
LOG_LEVEL = settings.logging.level
LOG_FORMAT = settings.logging.fmt

LLM_PROVIDER = settings.llm.provider
LLM_MODEL = settings.llm.model
LLM_TEMPERATURE = settings.llm.temperature
LLM_MAX_TOKENS = settings.llm.max_tokens
LLM_ANSWER_MAX_TOKENS = settings.llm.answer_max_tokens
LLM_SQL_CACHE_TTL_SECONDS = settings.llm.sql_cache_ttl_seconds
LLM_HYBRID_INTENT_ENABLED = settings.llm.hybrid_intent_enabled
LLM_HYBRID_INTENT_CONFIDENCE_THRESHOLD = settings.llm.hybrid_intent_confidence_threshold
OCI_GENAI_COMPARTMENT_ID = settings.llm.oci_compartment_id
OCI_GENAI_ENDPOINT = settings.llm.oci_endpoint
OCI_AUTH_TYPE = settings.llm.oci_auth_type
OCI_CONFIG_FILE = settings.llm.oci_config_file
OCI_CONFIG_PROFILE = settings.llm.oci_config_profile
OCI_REGION = settings.llm.oci_region

ORACLE_USER = settings.database.user
ORACLE_PASSWORD = settings.database.password
ORACLE_DSN = settings.database.resolved_dsn
ORACLE_CLOUDCONFIG_ZIP = settings.database.cloudconfig_zip
ORACLE_CONFIG_DIR = settings.database.config_dir
ORACLE_WALLET_LOCATION = settings.database.wallet_location
ORACLE_WALLET_PASSWORD = settings.database.wallet_password
ORACLE_POOL_MIN = settings.database.pool_min
ORACLE_POOL_MAX = settings.database.pool_max
ORACLE_POOL_INCREMENT = settings.database.pool_increment
ORACLE_STMT_CACHE_SIZE = settings.database.statement_cache_size

DATA_SOURCE_URL = settings.data.source_url
DATA_SOURCE_FORMAT = settings.data.source_format
DATA_FROM_YEAR = settings.data.from_year
RAPIDRAIL_OD_URL_TEMPLATE = settings.data.rapidrail_od_url_template
RAPIDRAIL_OD_CHUNK_SIZE = settings.data.rapidrail_od_chunk_size
RAPIDRAIL_OD_BATCH_SIZE = settings.data.rapidrail_od_batch_size
REQUEST_TIMEOUT_SECONDS = settings.data.request_timeout_seconds
MAX_RETRIES = settings.data.max_retries
BACKOFF_FACTOR = settings.data.backoff_factor
RETRY_STATUS_CODES = settings.data.retry_status_codes
BATCH_SIZE = settings.data.batch_size
