"""Fonctions communes aux modèles ML."""
from __future__ import annotations

import os
import pickle
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd

from jobinsight.config import get_settings


def models_dir() -> Path:
    path = Path(get_settings().models_dir)
    os.makedirs(path, exist_ok=True)
    return path


def jobs_frame(db, query: dict, fields: list[str]) -> pd.DataFrame:
    proj = {f: 1 for f in fields}
    proj["_id"] = 0
    return pd.DataFrame(list(db.jobs.find(query, proj)), columns=fields)


def job_text(row) -> str:
    """Texte utilisé par les modèles NLP : titre (pondéré x2) + tags + technos + description."""
    techs = row.get("technologies") if isinstance(row.get("technologies"), list) else []
    tags = row.get("tags") if isinstance(row.get("tags"), list) else []
    title = row.get("title") or ""
    desc = (row.get("description") or "")[:1500]
    return f"{title} {title} {' '.join(tags)} {' '.join(techs)} {desc}"


def save_model(name: str, obj: dict) -> str:
    """Enregistre un modèle avec le pickle standard (implémentation C), pas avec joblib.dump.

    Airflow importe dill, dont les versions < 0.4 remplacent à l'import les fonctions du pickle
    pur Python. joblib en copie la table au moment de son propre import : les modèles enregistrés
    dans Airflow référençaient alors `dill._dill` et l'API, qui n'a pas dill, ne pouvait plus les
    charger (estimation du salaire et classification en erreur). Le pickle C n'est pas touché par
    dill et joblib.load relit ce format sans changement.
    """
    obj = {**obj, "trained_at": datetime.now(timezone.utc).isoformat()}
    path = models_dir() / f"{name}.joblib"
    tmp = path.with_suffix(".tmp")
    with open(tmp, "wb") as fh:
        pickle.Pickler(fh, protocol=pickle.HIGHEST_PROTOCOL).dump(obj)
    os.replace(tmp, path)  # l'API ne lit jamais un fichier à moitié écrit
    return str(path)


def load_model(name: str) -> dict | None:
    path = models_dir() / f"{name}.joblib"
    return joblib.load(path) if path.exists() else None


def log_ml_run(db, model: str, metrics: dict, extra: dict | None = None) -> None:
    db.ml_runs.insert_one({"model": model, "metrics": metrics, **(extra or {}),
                           "created_at": datetime.now(timezone.utc)})
