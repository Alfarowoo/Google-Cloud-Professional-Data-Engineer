# Shared configuration loader
import os
import yaml
from pathlib import Path
from typing import Any, Dict


class Config:
    """Global configuration loader for the data platform."""

    _instance = None
    _config: Dict[str, Any] = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load()
        return cls._instance

    def _load(self):
        config_path = Path(__file__).parent.parent / "config" / "config.yaml"
        if config_path.exists():
            with open(config_path) as f:
                self._config = yaml.safe_load(f)
        self._config.setdefault("environment", os.getenv("ENVIRONMENT", "local"))

    def get(self, *keys: str, default=None):
        """Get a nested config value by key path."""
        value = self._config
        for key in keys:
            if isinstance(value, dict):
                value = value.get(key)
                if value is None:
                    return default
            else:
                return default
        return value

    @property
    def environment(self) -> str:
        return os.getenv("ENVIRONMENT") or self._config.get("project", {}).get("environment", "local")

    @property
    def is_local(self) -> bool:
        return self.environment == "local"

    @property
    def is_gcp(self) -> bool:
        return self.environment in ("dev", "staging", "prod")

    @property
    def gcp_project_id(self) -> str:
        return os.getenv("GCP_PROJECT_ID") or self.get("gcp", "project_id", default="dev-project")

    @property
    def gcp_region(self) -> str:
        return self.get("gcp", "region", default="us-central1")

    @property
    def raw_bucket(self) -> str:
        return os.getenv("RAW_BUCKET") or self.get("storage", "raw_bucket", default="data-lake-raw")

    @property
    def clean_bucket(self) -> str:
        return os.getenv("CLEAN_BUCKET") or self.get("storage", "clean_bucket", default="data-lake-clean")

    @property
    def curated_bucket(self) -> str:
        return os.getenv("CURATED_BUCKET") or self.get("storage", "curated_bucket", default="data-lake-curated")

    @property
    def bq_dataset(self) -> str:
        return os.getenv("BQ_DATASET") or self.get("bigquery", "dataset", default="analytics")


config = Config()
