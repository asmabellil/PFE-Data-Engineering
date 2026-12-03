"""Collecteur LinkedIn via JSearch : filtre LinkedIn, quotas, erreurs, standardisation et contrat."""
from dataclasses import replace

import mongomock
import pytest

from jobinsight.collectors.linkedin_jsearch import JSearchAuthError, LinkedInJSearchCollector, linkedin_link
from jobinsight.config import get_settings
from jobinsight.ingestion.contracts import validate_envelope
from jobinsight.processing.cleaning import normalize_contract
from jobinsight.processing.standardize import standardize
from test_collectors_fr import FakeSession, make_response

LINKEDIN_JOB = {
    "job_id": "abc==", "job_title": "Data Engineer", "employer_name": "Acme",
    "job_publisher": "LinkedIn", "job_apply_link": "https://fr.linkedin.com/jobs/view/123",
    "apply_options": [{"publisher": "LinkedIn", "apply_link": "https://fr.linkedin.com/jobs/view/123"}],
    "job_employment_type": "FULLTIME", "job_city": "Paris", "job_state": "Île-de-France",
    "job_country": "FR", "job_is_remote": False, "job_description": "Spark, Kafka, Airflow",
    "job_posted_at_datetime_utc": "2026-11-27T10:00:00.000Z",
    "job_min_salary": 50000, "job_max_salary": 60000, "job_salary_period": "YEAR",
}
# publiée ailleurs, mais aussi sur LinkedIn (option de candidature)
INDEED_ALSO_LINKEDIN = {**LINKEDIN_JOB, "job_id": "def==", "job_publisher": "Indeed",
                        "job_apply_link": "https://fr.indeed.com/x",
                        "apply_options": [{"publisher": "Indeed", "apply_link": "https://fr.indeed.com/x"},
                                          {"publisher": "LinkedIn", "apply_link": "https://fr.linkedin.com/jobs/view/456"}]}
NOT_LINKEDIN = {**LINKEDIN_JOB, "job_id": "ghi==", "job_publisher": "Indeed",
                "job_apply_link": "https://fr.indeed.com/y", "apply_options": []}


def settings(**kw):
    base = dict(request_delay_s=0, jsearch_api_key="rapid-SECRET", jsearch_countries=["fr"],
                jsearch_keywords=["data engineer"], jsearch_max_pages=1, jsearch_max_requests=4,
                jsearch_monthly_requests=180)
    return replace(get_settings(), **{**base, **kw})


def collector(handler, **kw):
    quota = mongomock.MongoClient().db.source_quota
    return LinkedInJSearchCollector(settings(**kw), session=FakeSession(handler), quota=quota), quota


def ok(jobs, cursor=None):
    return lambda m, u, p: make_response(200, {"status": "OK", "data": {"jobs": jobs, "cursor": cursor}})


def test_linkedin_link_detection():
    assert linkedin_link(LINKEDIN_JOB) == "https://fr.linkedin.com/jobs/view/123"
    assert linkedin_link(INDEED_ALSO_LINKEDIN) == "https://fr.linkedin.com/jobs/view/456"
    assert linkedin_link(NOT_LINKEDIN) is None


def test_keeps_only_linkedin_offers_with_linkedin_url():
    c, _ = collector(ok([LINKEDIN_JOB, INDEED_ALSO_LINKEDIN, NOT_LINKEDIN]))
    out = list(c.fetch())
    assert [j["job_id"] for j in out] == ["abc==", "def=="]
    assert all("linkedin.com" in j["_linkedin_url"] for j in out)


def test_uses_search_v2_with_linkedin_query_and_follows_cursor():
    pages = iter([({"jobs": [LINKEDIN_JOB], "cursor": "c2"}), ({"jobs": [INDEED_ALSO_LINKEDIN], "cursor": None})])
    c, _ = collector(lambda m, u, p: make_response(200, {"data": next(pages)}), jsearch_max_pages=3)
    out = list(c.fetch())
    calls = c.session.calls
    assert calls[0][1].endswith("/search-v2") and calls[0][2]["query"] == "data engineer via linkedin"
    assert "cursor" not in calls[0][2] and calls[1][2]["cursor"] == "c2"
    assert len(calls) == 2 and [j["job_id"] for j in out] == ["abc==", "def=="]


def test_run_budget_and_monthly_quota_are_enforced():
    c, quota = collector(ok([LINKEDIN_JOB]), jsearch_keywords=["a", "b", "c"], jsearch_max_requests=2)
    list(c.fetch())
    assert c.requests_made == 2
    month_doc = quota.find_one({})
    assert month_doc["requests"] == 2
    # mois presque épuisé : la source se désactive avec une raison claire
    quota.update_one({"_id": month_doc["_id"]}, {"$set": {"requests": 180}})
    c2 = LinkedInJSearchCollector(settings(), session=FakeSession(ok([])), quota=quota)
    enabled, reason = c2.is_enabled()
    assert not enabled and "quota mensuel" in reason


def test_disabled_without_key():
    c, _ = collector(ok([]), jsearch_api_key=None)
    assert c.is_enabled() == (False, "JSEARCH_API_KEY absente")


def test_auth_error_stops_source_and_hides_key():
    c, _ = collector(lambda m, u, p: make_response(403, {"message": "not subscribed"}))
    with pytest.raises(JSearchAuthError) as exc:
        list(c.fetch())
    assert "rapid-SECRET" not in str(exc.value)


def test_quota_429_stops_cleanly_with_warning():
    c, _ = collector(lambda m, u, p: make_response(429, {}), jsearch_keywords=["a", "b"])
    assert list(c.fetch()) == []
    assert c.requests_made == 1 and "429" in c.warnings[0]


def test_standardize_and_contract():
    payload = {**LINKEDIN_JOB, "_linkedin_url": "https://fr.linkedin.com/jobs/view/123", "_country": "fr"}
    d = standardize("linkedin", payload)
    assert d["country_hint"] == "France" and d["location_raw"] == "Paris, Île-de-France"
    assert d["salary_currency"] == "EUR" and d["salary_period"] == "yearly"
    assert d["url"].startswith("https://fr.linkedin.com/")
    assert normalize_contract(d["contract_raw"]) == "full_time"
    envelope = {"source": "linkedin", "source_kind": "api", "source_id": "abc==", "run_id": "r",
                "collected_at": "2026-11-29T00:00:00+00:00", "payload": payload}
    assert validate_envelope(envelope) == []


def test_keywords_rotate_between_runs():
    quota = mongomock.MongoClient().db.source_quota
    seen = []
    for _ in range(3):
        c = LinkedInJSearchCollector(settings(jsearch_keywords=["a", "b", "c"], jsearch_max_requests=1),
                                     session=FakeSession(ok([])), quota=quota)
        list(c.fetch())
        seen.append(c.session.calls[0][2]["query"])
    assert seen == ["a via linkedin", "b via linkedin", "c via linkedin"]
