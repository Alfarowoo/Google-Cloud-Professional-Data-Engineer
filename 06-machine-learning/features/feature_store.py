"""
Local Feature Store.

Provides:
  - Feature definitions with metadata (name, type, description, constraints)
  - Feature versioning (store historical snapshots)
  - Point-in-time correct feature retrieval
  - Feature validation (min/max, null rates, distributions)

Simulates a production feature store (e.g., Feast, Tecton)
for local development and portfolio demonstration.
"""

import json
import hashlib
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime
from typing import Any


class FeatureDefinition:
    """Schema for a single feature definition."""

    def __init__(
        self,
        name: str,
        dtype: str,
        description: str = "",
        source: str = "unknown",
        category: str = "unknown",
        min_value: float | None = None,
        max_value: float | None = None,
        default: Any = None,
        nullable: bool = False,
        expected_null_rate: float = 0.0,
        tags: list[str] | None = None,
    ):
        self.name = name
        self.dtype = dtype
        self.description = description
        self.source = source
        self.category = category
        self.min_value = min_value
        self.max_value = max_value
        self.default = default
        self.nullable = nullable
        self.expected_null_rate = expected_null_rate
        self.tags = tags or []
        self.created_at = datetime.utcnow().isoformat()

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "dtype": self.dtype,
            "description": self.description,
            "source": self.source,
            "category": self.category,
            "min_value": self.min_value,
            "max_value": self.max_value,
            "default": self.default,
            "nullable": self.nullable,
            "expected_null_rate": self.expected_null_rate,
            "tags": self.tags,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "FeatureDefinition":
        return cls(**{k: v for k, v in data.items() if k in cls.__init__.__code__.co_varnames})


class FeatureGroup:
    """A logical group of related features (e.g., 'customer_features')."""

    def __init__(self, name: str, description: str = ""):
        self.name = name
        self.description = description
        self.features: dict[str, FeatureDefinition] = {}
        self.version: str = "1.0.0"
        self.created_at = datetime.utcnow().isoformat()
        self.updated_at = self.created_at

    def add_feature(self, feature: FeatureDefinition) -> None:
        self.features[feature.name] = feature
        self.updated_at = datetime.utcnow().isoformat()

    def get_feature(self, name: str) -> FeatureDefinition | None:
        return self.features.get(name)

    def list_features(self) -> list[str]:
        return list(self.features.keys())

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "features": {k: v.to_dict() for k, v in self.features.items()},
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


class FeatureStore:
    """
    Local feature store with versioning and validation.

    Stores feature groups in a local directory as JSON snapshots.
    Supports point-in-time retrieval via timestamp filtering.
    """

    def __init__(self, base_path: str | Path = "feature_store_data"):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        self.groups: dict[str, FeatureGroup] = {}
        self._versions: dict[str, list[str]] = {}  # group_name -> [version_hashes]

    # ── Registration ────────────────────────────

    def register_group(self, name: str, description: str = "") -> FeatureGroup:
        """Register a new feature group."""
        group = FeatureGroup(name, description)
        self.groups[name] = group
        return group

    def get_or_create_group(self, name: str, description: str = "") -> FeatureGroup:
        """Get existing group or create a new one."""
        if name in self.groups:
            return self.groups[name]
        return self.register_group(name, description)

    def register_feature(
        self,
        group_name: str,
        name: str,
        dtype: str,
        description: str = "",
        **kwargs,
    ) -> None:
        """Register a feature under a group."""
        group = self.get_or_create_group(group_name)
        feature = FeatureDefinition(name=name, dtype=dtype, description=description, **kwargs)
        group.add_feature(feature)

    # ── Persistence & Versioning ────────────────

    def _version_hash(self, group: FeatureGroup) -> str:
        """Generate a content-hash version ID for a group."""
        raw = json.dumps(group.to_dict(), sort_keys=True, default=str)
        return hashlib.sha256(raw.encode()).hexdigest()[:12]

    def save_group(self, group_name: str) -> Path:
        """Save a feature group snapshot to disk."""
        group = self.groups.get(group_name)
        if group is None:
            raise ValueError(f"Group '{group_name}' not found")

        version = self._version_hash(group)
        group.version = version

        # Save versioned snapshot
        version_dir = self.base_path / group_name / "versions"
        version_dir.mkdir(parents=True, exist_ok=True)
        version_path = version_dir / f"{version}.json"
        version_path.write_text(
            json.dumps(group.to_dict(), indent=2, default=str), encoding="utf-8",
        )

        # Track version
        self._versions.setdefault(group_name, []).append(version)

        # Save latest
        latest_path = self.base_path / group_name / "latest.json"
        latest_path.write_text(
            json.dumps(group.to_dict(), indent=2, default=str), encoding="utf-8",
        )

        return latest_path

    def load_group(self, group_name: str, version: str | None = None) -> FeatureGroup:
        """Load a feature group, optionally at a specific version."""
        if version:
            version_path = self.base_path / group_name / "versions" / f"{version}.json"
            if not version_path.exists():
                raise FileNotFoundError(f"Version '{version}' not found for group '{group_name}'")
            data = json.loads(version_path.read_text(encoding="utf-8"))
        else:
            latest_path = self.base_path / group_name / "latest.json"
            if not latest_path.exists():
                raise FileNotFoundError(f"No saved group '{group_name}' found")
            data = json.loads(latest_path.read_text(encoding="utf-8"))

        group = FeatureGroup(data["name"], data.get("description", ""))
        group.version = data["version"]
        group.created_at = data["created_at"]
        group.updated_at = data["updated_at"]
        for fname, fdata in data["features"].items():
            group.add_feature(FeatureDefinition.from_dict(fdata))
        return group

    def list_versions(self, group_name: str) -> list[str]:
        """List available versions for a group."""
        version_dir = self.base_path / group_name / "versions"
        if not version_dir.exists():
            return []
        return sorted(p.stem for p in version_dir.glob("*.json"))

    # ── Point-in-time Retrieval ────────────────

    def get_features_at_time(
        self,
        group_name: str,
        timestamp: str | datetime,
    ) -> dict[str, FeatureDefinition]:
        """
        Retrieve the feature definition state as of a given timestamp.

        For the local store, this returns the latest definition if created_at <= timestamp.
        A production feature store would use time-travel queries.
        """
        target = pd.Timestamp(timestamp) if isinstance(timestamp, str) else timestamp
        group = self.load_group(group_name)
        return {
            name: feat
            for name, feat in group.features.items()
            if pd.Timestamp(feat.created_at) <= target
        }

    # ── Validation ─────────────────────────────

    def validate_features(
        self,
        data: pd.DataFrame,
        group_name: str | None = None,
    ) -> dict[str, list[str]]:
        """
        Validate a DataFrame against registered feature definitions.

        Returns a dict of {column_name: [validation_errors]}.
        """
        errors: dict[str, list[str]] = {}

        # Collect all feature definitions
        all_features: dict[str, FeatureDefinition] = {}
        if group_name:
            if group_name in self.groups:
                all_features.update(self.groups[group_name].features)
        else:
            for group in self.groups.values():
                all_features.update(group.features)

        for col in data.columns:
            if col not in all_features:
                continue

            feat = all_features[col]
            col_errors: list[str] = []
            series = data[col]

            # Null rate check
            null_rate = series.isnull().mean()
            if null_rate > feat.expected_null_rate + 0.05:  # 5% tolerance
                col_errors.append(
                    f"Null rate {null_rate:.2%} exceeds expected {feat.expected_null_rate:.2%}",
                )

            if not feat.nullable and null_rate > 0:
                col_errors.append(f"Column '{col}' is non-nullable but has {null_rate:.2%} nulls")

            # Numeric range checks
            if feat.dtype in ("float", "int") and not series.isnull().all():
                fallen = series.dropna()
                if feat.min_value is not None and (fallen < feat.min_value).any():
                    col_errors.append(
                        f"Values below min {feat.min_value}: {(fallen < feat.min_value).sum()} rows",
                    )
                if feat.max_value is not None and (fallen > feat.max_value).any():
                    col_errors.append(
                        f"Values above max {feat.max_value}: {(fallen > feat.max_value).sum()} rows",
                    )

            # Type check
            expected_dtype_map = {"float": "float64", "int": "int64", "bool": "bool"}
            if feat.dtype in expected_dtype_map:
                expected = expected_dtype_map[feat.dtype]
                if str(series.dtype) != expected and not series.isnull().all():
                    col_errors.append(
                        f"Expected dtype '{expected}', got '{series.dtype}'",
                    )

            if col_errors:
                errors[col] = col_errors

        return errors

    # ── Statistics ─────────────────────────────

    def compute_statistics(
        self,
        data: pd.DataFrame,
        feature_names: list[str] | None = None,
    ) -> dict[str, dict]:
        """
        Compute summary statistics for specified features.

        Returns a dict of {feature_name: {mean, std, min, max, null_rate, ...}}.
        """
        cols = feature_names or list(data.columns)
        stats = {}
        for col in cols:
            if col not in data.columns:
                continue
            series = data[col].dropna()
            s: dict = {
                "count": int(len(series)),
                "null_rate": float(data[col].isnull().mean()),
                "dtype": str(data[col].dtype),
            }
            if np.issubdtype(series.dtype, np.number):
                s.update({
                    "mean": float(series.mean()),
                    "std": float(series.std()),
                    "min": float(series.min()),
                    "max": float(series.max()),
                    "p25": float(series.quantile(0.25)),
                    "p50": float(series.quantile(0.50)),
                    "p75": float(series.quantile(0.75)),
                })
            stats[col] = s
        return stats

    # ── Built-in Registration ──────────────────

    def register_default_features(self) -> None:
        """Register all features from the portfolio project."""
        # Date features
        date_features = [
            ("day_of_week", "int", "Day of week (0=Monday, 6=Sunday)", "numeric", 0, 6),
            ("month", "int", "Calendar month (1-12)", "numeric", 1, 12),
            ("quarter", "int", "Calendar quarter (1-4)", "numeric", 1, 4),
            ("is_holiday", "int", "Holiday flag (0/1)", "categorical", 0, 1),
            ("is_weekend", "int", "Weekend flag (0/1)", "categorical", 0, 1),
            ("day_of_month", "int", "Day of month", "numeric", 1, 31),
        ]
        for name, dtype, desc, cat, mn, mx in date_features:
            self.register_feature(
                "date_features", name, dtype, description=desc,
                category=cat, min_value=mn, max_value=mx,
                source="engineered", default=0,
            )

        # Customer features
        customer_features = [
            ("tenure_days", "float", "Customer tenure in days", "numeric", 0),
            ("recency_days", "float", "Days since last purchase", "numeric", 0),
            ("total_orders", "int", "Total number of orders", "numeric", 0),
            ("total_spend", "float", "Total customer spend", "numeric", 0),
            ("avg_order_value", "float", "Average order value", "numeric", 0),
            ("purchase_frequency", "float", "Orders per month", "numeric", 0),
            ("support_tickets", "int", "Number of support tickets", "numeric", 0),
            ("payment_defaults", "int", "Number of payment defaults", "numeric", 0),
        ]
        for name, dtype, desc, cat, mn in customer_features:
            self.register_feature(
                "customer_features", name, dtype, description=desc,
                category=cat, min_value=mn,
                source="engineered",
            )

        # Product features
        product_features = [
            ("product_category", "str", "Product category", "categorical"),
            ("price_tier", "str", "Price tier (budget/mid/premium)", "categorical"),
            ("sku_seasonality", "float", "Seasonality coefficient", "numeric", -2.0, 2.0),
        ]
        for fd in product_features:
            kwargs = dict(zip(
                ["name", "dtype", "description", "category"],
                fd[:4],
            ))
            if len(fd) >= 5:
                kwargs["min_value"] = fd[4]
            if len(fd) >= 6:
                kwargs["max_value"] = fd[5]
            self.register_feature("product_features", source="engineered", **kwargs)

        # Rolling features
        rolling_features = [
            ("sales_7d_avg", "float", "Rolling 7-day average sales", "numeric", 0),
            ("sales_30d_avg", "float", "Rolling 30-day average sales", "numeric", 0),
            ("sales_90d_avg", "float", "Rolling 90-day average sales", "numeric", 0),
            ("sales_7d_std", "float", "Rolling 7-day sales std", "numeric", 0),
            ("sales_30d_std", "float", "Rolling 30-day sales std", "numeric", 0),
            ("sales_90d_std", "float", "Rolling 90-day sales std", "numeric", 0),
        ]
        for name, dtype, desc, cat, mn in rolling_features:
            self.register_feature(
                "rolling_features", name, dtype, description=desc,
                category=cat, min_value=mn,
                source="engineered",
            )


# ──────────────────────────────────────────────
# Convenience: get a pre-populated store
# ──────────────────────────────────────────────

def get_default_store(base_path: str | Path = "feature_store_data") -> FeatureStore:
    """Get a FeatureStore with all default features registered."""
    store = FeatureStore(base_path)
    store.register_default_features()
    return store
