"""Collecteur LinkedIn – offres publiées sur LinkedIn, obtenues via l'API JSearch (RapidAPI).

Pourquoi pas LinkedIn directement : LinkedIn n'a pas d'API publique pour les offres d'emploi et
ses conditions d'utilisation interdisent le scraping. JSearch est une API commerciale, avec clé,
qui indexe les offres de Google for Jobs ; chaque offre indique où elle est publiée
(``job_publisher``, ``apply_options``). On ne garde que les offres publiées sur LinkedIn, avec
leur lien LinkedIn : la source "linkedin" du projet contient donc de vraies offres LinkedIn,
obtenues par une voie autorisée.

Quota : l'offre gratuite de JSearch est limitée (environ 200 requêtes par mois) alors que le DAG
tourne toutes les 6 heures. Deux plafonds :
- JSEARCH_MAX_REQUESTS : requêtes au plus par run ;
- JSEARCH_MONTHLY_REQUESTS : requêtes au plus par mois calendaire, compteur conservé dans MongoDB
  (collection ``source_quota``) car le disque du conteneur Airflow n'est pas persistant.
Quota atteint -> la source est "skipped" avec la raison, les autres sources continuent.

Sécurité : la clé passe dans un en-tête (X-RapidAPI-Key), jamais dans l'URL ni dans les logs.
"""
from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any

import requests

from jobinsight.collectors.base import BaseCollector

# /search a été retiré par JSearch (404 « Endpoint '/search' does not exist ») : /search-v2 renvoie
# les offres dans data.jobs et pagine par curseur (data.cursor) au lieu d'un numéro de page
URL = "https://jsearch.p.rapidapi.com/search-v2"
HOST = "jsearch.p.rapidapi.com"
PUBLISHER = "linkedin"
# « via linkedin » cible les offres diffusées sur LinkedIn dans Google for Jobs : 9 offres LinkedIn
# sur 10 au lieu de 2 sur 10 sans ce suffixe (mesuré le 03/12/2026), donc 4 à 5 fois moins de quota
QUERY_SUFFIX = " via linkedin"


class JSearchAuthError(RuntimeError):
    """Clé refusée ou abonnement absent : inutile de continuer, la source échoue."""


class JSearchQuotaError(RuntimeError):
    """Quota RapidAPI épuisé (HTTP 429) : arrêt propre de la collecte."""


def linkedin_link(job: dict[str, Any]) -> str | None:
    """Lien LinkedIn de l'offre, ou None si l'offre n'est pas publiée sur LinkedIn."""
    for option in job.get("apply_options") or []:
        if PUBLISHER in str(option.get("publisher", "")).lower() and option.get("apply_link"):
            return option["apply_link"]
    if PUBLISHER in str(job.get("job_publisher", "")).lower():
        return job.get("job_apply_link")
    return None


class LinkedInJSearchCollector(BaseCollector):
    name = "linkedin"
    kind = "api"

    def __init__(self, settings, session: requests.Session | None = None, quota=None):
        super().__init__(settings, session)
        self.warnings: list[str] = []
        self.requests_made = 0
        self._quota = quota  # injectable pour les tests ; sinon compteur MongoDB

    # ------------------------------------------------------------------ quota mensuel
    def _month(self) -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def _quota_collection(self):
        if self._quota is None:
            from pymongo import MongoClient

            client = MongoClient(self.settings.mongo_uri, serverSelectionTimeoutMS=5000)
            self._quota = client[self.settings.mongo_db]["source_quota"]
        return self._quota

    def _used_this_month(self) -> int:
        try:
            doc = self._quota_collection().find_one({"_id": f"{self.name}:{self._month()}"})
            return int((doc or {}).get("requests", 0))
        except Exception as exc:  # MongoDB indisponible : seul le plafond par run s'applique
            self.log.warning("compteur de quota illisible (%s), plafond par run seulement", type(exc).__name__)
            return 0

    def _count_request(self) -> None:
        self.requests_made += 1
        try:
            self._quota_collection().update_one(
                {"_id": f"{self.name}:{self._month()}"},
                {"$inc": {"requests": 1}, "$set": {"updated_at": datetime.now(timezone.utc)}},
                upsert=True,
            )
        except Exception:
            pass

    def _budget(self) -> int:
        left_month = self.settings.jsearch_monthly_requests - self._used_this_month()
        return max(0, min(self.settings.jsearch_max_requests, left_month))

    # ------------------------------------------------------------------ interface BaseCollector
    def is_enabled(self):
        if not self.settings.jsearch_api_key:
            return False, "JSEARCH_API_KEY absente"
        if self._budget() == 0:
            return False, (f"quota mensuel JSearch atteint ({self.settings.jsearch_monthly_requests} "
                           "requêtes), reprise le mois prochain")
        return True, ""

    def source_id(self, payload):
        return payload["job_id"]

    def fetch(self) -> Iterator[dict[str, Any]]:
        budget = self._budget()
        searches = [(c, k) for c in self.settings.jsearch_countries for k in self.settings.jsearch_keywords]
        # rotation : avec 1 requête par run, chaque run reprend au mot-clé suivant (compteur du mois)
        start = self._used_this_month() % len(searches) if searches else 0
        for country, keyword in searches[start:] + searches[:start]:
            cursor = None
            for page in range(1, self.settings.jsearch_max_pages + 1):
                if self.requests_made >= budget:
                    self.log.info("budget de %s requêtes atteint pour ce run", budget)
                    return
                try:
                    jobs, cursor = self._search(keyword, country, cursor)
                except JSearchAuthError:
                    raise
                except JSearchQuotaError as exc:  # arrêt propre : les offres déjà reçues sont gardées
                    self._warn(str(exc))
                    return
                except (requests.RequestException, RuntimeError, ValueError) as exc:
                    self._warn(f"recherche {country}/{keyword} page {page} abandonnée : "
                               f"{type(exc).__name__}: {exc}")
                    break
                kept = 0
                for job in jobs:
                    link = linkedin_link(job)
                    if link:
                        kept += 1
                        yield {**job, "_linkedin_url": link, "_country": country}
                self.log.info("%s/%s page %s : %s offres, %s publiées sur LinkedIn",
                              country, keyword, page, len(jobs), kept)
                if not cursor or not jobs:
                    break

    # ------------------------------------------------------------------ HTTP
    def _search(self, keyword: str, country: str, cursor: str | None) -> tuple[list[dict[str, Any]], str | None]:
        params = {"query": keyword + QUERY_SUFFIX, "country": country, "num_pages": 1,
                  "date_posted": self.settings.jsearch_date_posted}
        if cursor:
            params["cursor"] = cursor
        headers = {"X-RapidAPI-Key": self.settings.jsearch_api_key, "X-RapidAPI-Host": HOST}
        try:
            resp = self.session.get(URL, params=params, headers=headers, timeout=60)
        finally:
            self._count_request()
            self.polite_pause()
        if resp.status_code in (401, 403):
            raise JSearchAuthError(
                f"clé JSearch refusée (HTTP {resp.status_code}) : vérifier JSEARCH_API_KEY et "
                "l'abonnement à JSearch sur RapidAPI")
        if resp.status_code == 429:
            raise JSearchQuotaError("quota RapidAPI épuisé (HTTP 429)")
        if resp.status_code != 200:
            raise RuntimeError(f"HTTP {resp.status_code}")
        data = (resp.json() or {}).get("data") or {}
        if isinstance(data, list):  # ancien format (/search) : liste directe, pas de curseur
            return data, None
        return data.get("jobs") or [], data.get("cursor")

    def _warn(self, message: str) -> None:
        self.log.warning(message)
        self.warnings.append(message)
