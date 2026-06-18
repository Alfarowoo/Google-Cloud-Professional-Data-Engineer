"""
Customer Churn Prediction Model — XGBoost Classifier.

Generates synthetic customer data (10K customers, 30+ features), trains
an XGBoost classifier with hyperparameter tuning (GridSearchCV), handles
class imbalance with SMOTE, evaluates with AUC-ROC / Precision-Recall / F1,
and provides SHAP explanations.

Business context: Retention marketing, customer success, risk scoring.
"""

import random
import json
import numpy as np
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta

from sklearn.model_selection import train_test_split, GridSearchCV, StratifiedKFold
from sklearn.preprocessing import StandardScaler, LabelEncoder
from sklearn.metrics import (
    classification_report, confusion_matrix, roc_auc_score,
    average_precision_score, f1_score, precision_score, recall_score,
    roc_curve, precision_recall_curve,
)
from sklearn.pipeline import Pipeline
import xgboost as xgb
from imblearn.over_sampling import SMOTE
from imblearn.pipeline import Pipeline as ImbPipeline

import warnings
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", category=UserWarning)


RANDOM_SEED = 42
random.seed(RANDOM_SEED)
np.random.seed(RANDOM_SEED)

MODEL_DIR = Path(__file__).parent.parent / "models" / "artifacts"
MODEL_DIR.mkdir(parents=True, exist_ok=True)


# ──────────────────────────────────────────────
# 1. Synthetic Customer Data Generation
# ──────────────────────────────────────────────

def generate_churn_data(
    n_customers: int = 10_000,
    churn_rate: float = 0.18,  # ~18% baseline churn
) -> pd.DataFrame:
    """
    Generate synthetic customer data with churn labels.

    Creates realistic patterns: churners have shorter tenure,
    more support tickets, more payment issues, lower engagement.

    Parameters
    ----------
    n_customers : int
        Number of customer records.
    churn_rate : float
        Base churn rate for the dataset.

    Returns
    -------
    pd.DataFrame with features + 'churned' target column.
    """
    n = n_customers
    np.random.seed(RANDOM_SEED)

    # ── Demographics ──
    age = np.random.randint(18, 75, n).astype(float)
    gender = np.random.choice(["M", "F", "O"], n, p=[0.48, 0.48, 0.04])
    region = np.random.choice(
        ["Northeast", "Midwest", "South", "West"], n, p=[0.20, 0.22, 0.35, 0.23],
    )

    # ── Tenure & Account ──
    tenure_days = np.random.exponential(scale=400, size=n).astype(int).clip(1, 1500)
    contract_type = np.random.choice(
        ["month-to-month", "1-year", "2-year"], n,
        p=[0.45, 0.35, 0.20],
    )
    payment_method = np.random.choice(
        ["credit_card", "debit", "bank_transfer", "paypal"], n,
        p=[0.35, 0.30, 0.20, 0.15],
    )

    # ── Usage Patterns ──
    # Log-normal for positive skewed data
    monthly_charges = np.random.lognormal(mean=3.8, sigma=0.4, size=n)
    total_charges = monthly_charges * tenure_days / 30.0

    # Number of services subscribed
    num_services = np.random.poisson(lam=3, size=n).clip(1, 8)

    # Online services
    has_internet = np.random.binomial(1, 0.78, n)
    has_tech_support = np.random.binomial(1, 0.29, n)
    has_streaming = np.random.binomial(1, 0.38, n)
    has_online_security = np.random.binomial(1, 0.35, n)

    # ── Engagement ──
    login_frequency = np.random.poisson(lam=12, size=n)  # logins per month
    avg_session_minutes = np.random.lognormal(mean=3.0, sigma=0.6, size=n)

    # Product usage (number of features used)
    feature_usage_rate = np.random.beta(a=3, b=2, size=n)

    # ── Support ──
    support_tickets = np.random.poisson(lam=0.8, size=n)
    avg_resolution_hours = np.random.lognormal(mean=2.0, sigma=0.8, size=n)
    satisfaction_score = np.random.choice([1, 2, 3, 4, 5], n, p=[0.05, 0.10, 0.20, 0.40, 0.25])

    # ── Payment History ──
    payment_defaults = np.random.poisson(lam=0.2, size=n)
    late_payments = np.random.poisson(lam=0.5, size=n)

    # ── Competition ──
    competitor_offers_received = np.random.poisson(lam=1.5, size=n)
    has_competitor_product = np.random.binomial(1, 0.12, n)

    # ── Churn Label ──
    # Build churn probability from patterns
    logit = (
        -2.5  # base
        + 0.003 * np.clip(age - 40, 0, None)           # older → slightly more churn
        - 0.005 * tenure_days                            # longer tenure → less churn
        + 0.6 * (contract_type == "month-to-month").astype(float)  # monthly → more churn
        + 0.4 * (payment_method == "credit_card").astype(float)
        - 0.1 * num_services
        - 0.02 * login_frequency
        - 0.3 * has_tech_support
        + 0.15 * support_tickets
        + 0.3 * payment_defaults
        + 0.25 * late_payments
        + 0.02 * competitor_offers_received
        - 0.4 * satisfaction_score
        - 0.1 * has_online_security
        + 0.3 * (tenure_days < 90).astype(float)        # early tenure risk
    )
    churn_prob = 1.0 / (1.0 + np.exp(-logit))
    # Scale to match desired churn_rate
    churn_prob = churn_prob * (churn_rate / churn_prob.mean())

    churned = np.random.binomial(1, churn_prob.clip(0, 1))

    # ── Assemble DataFrame ──
    df = pd.DataFrame({
        "customer_id": [f"CUST_{i:05d}" for i in range(n)],
        "age": age,
        "gender": gender,
        "region": region,
        "tenure_days": tenure_days,
        "contract_type": contract_type,
        "payment_method": payment_method,
        "monthly_charges": monthly_charges,
        "total_charges": total_charges,
        "num_services": num_services,
        "has_internet": has_internet,
        "has_tech_support": has_tech_support,
        "has_streaming": has_streaming,
        "has_online_security": has_online_security,
        "login_frequency": login_frequency,
        "avg_session_minutes": avg_session_minutes,
        "feature_usage_rate": feature_usage_rate,
        "support_tickets": support_tickets,
        "avg_resolution_hours": avg_resolution_hours,
        "satisfaction_score": satisfaction_score,
        "payment_defaults": payment_defaults,
        "late_payments": late_payments,
        "competitor_offers_received": competitor_offers_received,
        "has_competitor_product": has_competitor_product,
        "churned": churned,
    })

    # Add churn rate label
    actual_rate = df["churned"].mean()
    print(f"  Generated {n:,} customer records ({actual_rate:.1%} churn rate)")

    return df


# ──────────────────────────────────────────────
# 2. Feature Engineering
# ──────────────────────────────────────────────

def engineer_churn_features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """
    Engineer features for churn prediction.

    Creates interaction features and encoded categoricals.

    Returns
    -------
    X (feature DataFrame), y (target Series).
    """
    data = df.copy()

    # ── Categorical encoding ──
    cat_cols = ["gender", "region", "contract_type", "payment_method"]
    for col in cat_cols:
        le = LabelEncoder()
        data[f"{col}_encoded"] = le.fit_transform(data[col].astype(str))

    # ── Interaction features ──
    data["charges_per_service"] = data["monthly_charges"] / (data["num_services"] + 1)
    data["support_per_tenure"] = data["support_tickets"] / (data["tenure_days"] / 30.0 + 1)
    data["avg_charge_per_login"] = data["monthly_charges"] / (data["login_frequency"] + 1)
    data["tenure_years"] = data["tenure_days"] / 365.0
    data["is_early_tenure"] = (data["tenure_days"] < 90).astype(int)
    data["engagement_score"] = (
        data["login_frequency"] * 0.3
        + data["feature_usage_rate"] * 100 * 0.3
        + (6 - data["satisfaction_score"]) * 10 * 0.4
    )
    data["payment_risk_score"] = (
        data["payment_defaults"] * 3 + data["late_payments"] * 2
    )
    data["support_severity"] = data["support_tickets"] * data["avg_resolution_hours"]
    data["tenure_charge_interaction"] = data["tenure_days"] * data["monthly_charges"] / 1000

    # ── Log transforms (skewed features) ──
    data["log_tenure"] = np.log1p(data["tenure_days"])
    data["log_total_charges"] = np.log1p(data["total_charges"])
    data["log_monthly_charges"] = np.log1p(data["monthly_charges"])

    # ── Select feature columns ──
    feature_cols = [
        # Numeric raw
        "age", "tenure_days", "monthly_charges", "total_charges",
        "num_services", "has_internet", "has_tech_support", "has_streaming",
        "has_online_security", "login_frequency", "avg_session_minutes",
        "feature_usage_rate", "support_tickets", "avg_resolution_hours",
        "satisfaction_score", "payment_defaults", "late_payments",
        "competitor_offers_received", "has_competitor_product",
        # Encoded categoricals
        "gender_encoded", "region_encoded", "contract_type_encoded",
        "payment_method_encoded",
        # Interactions
        "charges_per_service", "support_per_tenure", "avg_charge_per_login",
        "tenure_years", "is_early_tenure", "engagement_score",
        "payment_risk_score", "support_severity", "tenure_charge_interaction",
        # Log transforms
        "log_tenure", "log_total_charges", "log_monthly_charges",
    ]

    X = data[feature_cols]
    y = data["churned"]

    return X, y


# ──────────────────────────────────────────────
# 3. Model Training with Hyperparameter Tuning
# ──────────────────────────────────────────────

def train_xgboost_model(
    X: pd.DataFrame,
    y: pd.Series,
    use_smote: bool = True,
    tune_hyperparams: bool = True,
) -> tuple[xgb.XGBClassifier, dict, dict]:
    """
    Train an XGBoost classifier with SMOTE and optional hyperparameter tuning.

    Parameters
    ----------
    X : pd.DataFrame
        Feature matrix.
    y : pd.Series
        Binary target (0=no churn, 1=churn).
    use_smote : bool
        Apply SMOTE oversampling for class imbalance.
    tune_hyperparams : bool
        Run GridSearchCV for hyperparameter tuning.

    Returns
    -------
    tuple of (trained model, test metrics dict, best params dict).
    """
    # Split
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=RANDOM_SEED, stratify=y,
    )
    print(f"  Train: {X_train.shape[0]:,} rows, Test: {X_test.shape[0]:,} rows")
    print(f"  Train churn rate: {y_train.mean():.2%}")
    print(f"  Test churn rate:  {y_test.mean():.2%}")

    # Scale
    scaler = StandardScaler()
    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    # SMOTE
    if use_smote:
        smote = SMOTE(random_state=RANDOM_SEED)
        X_train_res, y_train_res = smote.fit_resample(X_train_scaled, y_train)
        print(f"  After SMOTE: {X_train_res.shape[0]:,} rows")
    else:
        X_train_res, y_train_res = X_train_scaled, y_train

    # Hyperparameter tuning
    best_params = {}
    if tune_hyperparams:
        print("\n  Running GridSearchCV for hyperparameter tuning...")

        param_grid = {
            "n_estimators": [100, 200],
            "max_depth": [3, 5, 7],
            "learning_rate": [0.01, 0.1],
            "subsample": [0.8, 1.0],
            "colsample_bytree": [0.8, 1.0],
        }

        xgb_clf = xgb.XGBClassifier(
            random_state=RANDOM_SEED,
            eval_metric="logloss",
            use_label_encoder=False,
            early_stopping_rounds=10,
        )

        cv = StratifiedKFold(n_splits=3, shuffle=True, random_state=RANDOM_SEED)

        grid_search = GridSearchCV(
            estimator=xgb_clf,
            param_grid=param_grid,
            cv=cv,
            scoring="roc_auc",
            n_jobs=-1,
            verbose=0,
        )

        grid_search.fit(X_train_res, y_train_res)
        best_model = grid_search.best_estimator_
        best_params = grid_search.best_params_
        print(f"  Best params: {best_params}")
        print(f"  Best CV AUC-ROC: {grid_search.best_score_:.4f}")
    else:
        best_model = xgb.XGBClassifier(
            n_estimators=200,
            max_depth=5,
            learning_rate=0.1,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=RANDOM_SEED,
            eval_metric="logloss",
            use_label_encoder=False,
        )
        best_model.fit(X_train_res, y_train_res)

    # Evaluate
    y_pred = best_model.predict(X_test_scaled)
    y_proba = best_model.predict_proba(X_test_scaled)[:, 1]

    metrics = {
        "roc_auc": float(roc_auc_score(y_test, y_proba)),
        "average_precision": float(average_precision_score(y_test, y_proba)),
        "f1": float(f1_score(y_test, y_pred)),
        "precision": float(precision_score(y_test, y_pred)),
        "recall": float(recall_score(y_test, y_pred)),
    }

    print(f"\n  Test Performance:")
    for k, v in metrics.items():
        print(f"    {k}: {v:.4f}")

    # Store scaler and test data for later use
    best_model._scaler = scaler
    best_model._X_test = X_test
    best_model._y_test = y_test
    best_model._X_test_scaled = X_test_scaled
    best_model._feature_names = list(X.columns)

    return best_model, metrics, best_params


# ──────────────────────────────────────────────
# 4. Feature Importance
# ──────────────────────────────────────────────

def get_feature_importance(model: xgb.XGBClassifier) -> pd.DataFrame:
    """
    Get feature importance from trained XGBoost model.

    Returns
    -------
    pd.DataFrame sorted by importance (descending).
    """
    importance = model.feature_importances_
    features = getattr(model, "_feature_names", [f"f{i}" for i in range(len(importance))])

    df = pd.DataFrame({
        "feature": features,
        "importance": importance,
    }).sort_values("importance", ascending=False).reset_index(drop=True)
    df["cumulative_importance"] = df["importance"].cumsum()

    return df


# ──────────────────────────────────────────────
# 5. SHAP Explanations
# ──────────────────────────────────────────────

def compute_shap_values(
    model: xgb.XGBClassifier,
    X: pd.DataFrame | None = None,
    n_samples: int = 500,
) -> tuple:
    """
    Compute SHAP values for model interpretability.

    Parameters
    ----------
    model : XGBClassifier
        Trained model.
    X : pd.DataFrame, optional
        Data to explain. Uses test set stored in model if None.
    n_samples : int
        Number of samples for SHAP computation (speed trade-off).

    Returns
    -------
    (shap_values, expected_value, X_explained)
    """
    try:
        import shap

        if X is None:
            X = getattr(model, "_X_test", None)
            if X is None:
                raise ValueError("No data provided for SHAP explanation")

        # Sample if needed
        if len(X) > n_samples:
            X_explained = X.sample(n=n_samples, random_state=RANDOM_SEED)
        else:
            X_explained = X

        # For XGBoost, use TreeExplainer
        explainer = shap.TreeExplainer(model)
        shap_values = explainer.shap_values(X_explained)

        return shap_values, explainer.expected_value, X_explained

    except ImportError:
        print("  SHAP not installed. Skipping SHAP explanations.")
        return None, None, None


def summarize_shap(shap_values, X: pd.DataFrame, feature_names: list[str]) -> pd.DataFrame:
    """Summarize mean absolute SHAP values per feature."""
    mean_abs_shap = np.abs(shap_values).mean(axis=0)
    return pd.DataFrame({
        "feature": feature_names,
        "mean_abs_shap": mean_abs_shap,
    }).sort_values("mean_abs_shap", ascending=False).reset_index(drop=True)


# ──────────────────────────────────────────────
# 6. Model Serialization
# ──────────────────────────────────────────────

def save_churn_model(
    model: xgb.XGBClassifier,
    metrics: dict,
    best_params: dict,
    name: str = "churn_prediction",
) -> Path:
    """
    Serialize the trained model and metrics.

    Parameters
    ----------
    model : XGBClassifier
        Trained model.
    metrics : dict
        Evaluation metrics.
    best_params : dict
        Best hyperparameters (if tuned).
    name : str
        Model name.

    Returns
    -------
    Path to the saved model file.
    """
    import joblib

    model_path = MODEL_DIR / f"{name}.pkl"
    joblib.dump(model, model_path)

    # Save metrics and params
    meta = {
        "metrics": metrics,
        "best_params": best_params,
        "saved_at": datetime.utcnow().isoformat(),
        "n_features": len(getattr(model, "_feature_names", [])),
    }
    meta_path = MODEL_DIR / f"{name}_metadata.json"
    meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    return model_path


# ──────────────────────────────────────────────
# 7. Main Entry Point
# ──────────────────────────────────────────────

def main(
    n_customers: int = 10_000,
    use_smote: bool = True,
    tune_hyperparams: bool = True,
    compute_shap: bool = True,
    save: bool = True,
) -> dict:
    """
    Run the full churn prediction pipeline.

    Parameters
    ----------
    n_customers : int
        Number of synthetic customer records.
    use_smote : bool
        Apply SMOTE for class imbalance.
    tune_hyperparams : bool
        Run hyperparameter tuning.
    compute_shap : bool
        Compute SHAP explanations.
    save : bool
        Save the trained model.

    Returns
    -------
    dict with keys: model, metrics, best_params, feature_importance, shap_summary,
    model_path.
    """
    print("=" * 60)
    print("CUSTOMER CHURN PREDICTION — XGBoost Classifier")
    print("=" * 60)

    # Step 1: Generate data
    print(f"\n[1/4] Generating {n_customers:,} customer records...")
    df = generate_churn_data(n_customers=n_customers)
    print(f"  Columns: {len(df.columns)}")

    # Step 2: Feature engineering
    print("\n[2/4] Engineering features...")
    X, y = engineer_churn_features(df)
    print(f"  Features: {X.shape[1]}")
    print(f"  Samples: {X.shape[0]:,}")

    # Step 3: Train model
    print("\n[3/4] Training XGBoost model...")
    model, metrics, best_params = train_xgboost_model(
        X, y, use_smote=use_smote, tune_hyperparams=tune_hyperparams,
    )

    # Feature importance
    print("\n  Top 10 features by importance:")
    fi = get_feature_importance(model)
    for _, row in fi.head(10).iterrows():
        print(f"    {row['feature']}: {row['importance']:.4f}")

    # SHAP
    shap_summary = None
    if compute_shap:
        print("\n  Computing SHAP values...")
        shap_values, expected_val, X_shap = compute_shap_values(model, X, n_samples=500)
        if shap_values is not None:
            shap_summary = summarize_shap(shap_values, X_shap, model._feature_names)
            print("  Top 10 SHAP features:")
            for _, row in shap_summary.head(10).iterrows():
                print(f"    {row['feature']}: {row['mean_abs_shap']:.4f}")

    # Step 4: Save
    model_path = None
    if save:
        print("\n[4/4] Saving model...")
        model_path = save_churn_model(model, metrics, best_params)
        print(f"  Model saved to: {model_path}")

    print("\n" + "=" * 60)
    print("CHURN PREDICTION COMPLETE")
    print("=" * 60)

    return {
        "model": model,
        "metrics": metrics,
        "best_params": best_params,
        "feature_importance": fi.to_dict(orient="records"),
        "shap_summary": shap_summary.to_dict(orient="records") if shap_summary is not None else None,
        "model_path": str(model_path) if model_path else None,
        "type": "churn_prediction",
    }


if __name__ == "__main__":
    main()
