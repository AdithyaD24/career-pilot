"""Add from job link: page parsing (no network) and the endpoint (fetch mocked)."""

import json

import pytest
from fastapi.testclient import TestClient

from app.core import fetch
from app.core.config import get_settings
from app.core.fetch import FetchError, Page
from app.services import job_link

LINK = "/api/v1/jobs/from-link"

JSON_LD_PAGE = """<!doctype html><html><head>
<title>Backend Engineer - Acme Careers</title>
<script type="application/ld+json">
{"@context": "https://schema.org", "@graph": [{"@type": "Organization", "name": "Acme"},
 {"@type": "JobPosting", "title": "Senior Backend Engineer",
  "hiringOrganization": {"@type": "Organization", "name": "Acme Technologies"},
  "jobLocation": [{"@type": "Place", "address": {"addressLocality": "Bengaluru", "addressRegion": "Karnataka",
                   "addressCountry": "IN"}}],
  "baseSalary": {"@type": "MonetaryAmount", "currency": "INR",
                 "value": {"@type": "QuantitativeValue", "minValue": 1800000, "maxValue": 2600000, "unitText": "YEAR"}},
  "description": "&lt;p&gt;We use Python, FastAPI and PostgreSQL on AWS. Python everywhere.&lt;/p&gt;&lt;p&gt;Nice to have: Kubernetes, Go, Kafka. Get some rest!&lt;/p&gt;"}]}
</script></head><body><h1>Senior Backend Engineer</h1></body></html>"""


def test_parse_schema_org_job_posting():
    draft = job_link.parse_page("https://careers.acme.example/jobs/1", JSON_LD_PAGE, [])
    assert draft.role == "Senior Backend Engineer" and draft.company == "Acme Technologies"
    assert draft.location == "Bengaluru, Karnataka"
    assert (draft.min_ctc, draft.max_ctc) == (18, 26)
    assert draft.source == "schema.org JobPosting"
    assert draft.skills[0] == "Python"  # mentioned most
    assert {"FastAPI", "PostgreSQL", "AWS", "Kubernetes", "Go", "Kafka"} <= set(draft.skills)
    assert "REST" not in draft.skills  # "get some rest" isn't a skill


def test_parse_linkedin_title_and_remote():
    page = """<html><head>
    <meta property="og:title" content="Globex hiring Remote Data Engineer in India | LinkedIn">
    <meta property="og:description" content="Spark, Airflow and dbt. 12-18 LPA.">
    </head><body>Apply now</body></html>"""
    draft = job_link.parse_page("https://www.linkedin.com/jobs/view/123", page, ["Airflow"])
    assert draft.company == "Globex" and draft.role == "Remote Data Engineer" and draft.location == "India"
    assert draft.work_mode == "remote"
    assert (draft.min_ctc, draft.max_ctc) == (12, 18)
    assert {"Spark", "Airflow", "dbt"} <= set(draft.skills)


def test_parse_plain_title_uses_the_site_for_the_company():
    page = """<html><head><title>Frontend Developer | Initech Careers</title>
    <meta property="og:site_name" content="Initech Careers"></head>
    <body><p>React, TypeScript and Next.js. Hybrid, 3 days in office.</p></body></html>"""
    draft = job_link.parse_page("https://careers.initech.example/jobs/9", page, [])
    assert draft.role == "Frontend Developer" and draft.company == "Initech"
    assert {"React", "TypeScript", "Next.js"} <= set(draft.skills)


def test_parse_page_with_nothing_useful():
    draft = job_link.parse_page("https://www.indeed.com/viewjob?jk=1", "<html><body>Hi</body></html>", [])
    assert draft.company == "" and draft.role == "" and draft.found() == []


def test_go_is_only_a_skill_in_a_list():
    assert "Go" in job_link.find_skills("Languages: Python, Go, Rust", [])
    assert "Go" not in job_link.find_skills("You will go above and beyond. Let's go!", [])


@pytest.fixture
def pages(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """URL -> body served by a fake fetch_page."""
    served: dict[str, str] = {}

    def fake_fetch(url: str, accept: str = "") -> Page:
        if url not in served:
            raise FetchError("The page answered with an error (HTTP 404)")
        return Page(url=url, content_type="text/html", text=served[url])

    monkeypatch.setattr(job_link, "fetch_page", fake_fetch)
    return served


def test_lookup_endpoint(auth_client: TestClient, pages: dict[str, str]):
    pages["https://careers.acme.example/jobs/1"] = JSON_LD_PAGE
    response = auth_client.post(LINK, json={"url": "https://careers.acme.example/jobs/1"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert (
        body["company"] == "Acme Technologies" and body["source_url"] == "https://careers.acme.example/jobs/1"
    )
    assert set(body["found"]) >= {"company", "role", "location", "min_ctc", "skills"}
    assert body["description"].startswith("We use Python, FastAPI and PostgreSQL on AWS. Python everywhere.")
    assert "<p>" not in body["description"] and "Get some rest!" in body["description"]

    missing = auth_client.post(LINK, json={"url": "https://careers.acme.example/jobs/404"})
    assert missing.status_code == 400 and "by hand" in missing.json()["detail"]
    assert auth_client.post(LINK, json={"url": "ftp://example.com/job"}).status_code == 422


def test_lookup_uses_the_greenhouse_api(auth_client: TestClient, pages: dict[str, str]):
    pages["https://boards-api.greenhouse.io/v1/boards/acme/jobs/4012"] = json.dumps(
        {
            "title": "Site Reliability Engineer",
            "company_name": "Acme Inc",
            "location": {"name": "Hyderabad"},
            "content": "&lt;p&gt;Terraform, Kubernetes and Python. 30 - 45 LPA&lt;/p&gt;",
        }
    )
    body = auth_client.post(LINK, json={"url": "https://boards.greenhouse.io/acme/jobs/4012"}).json()
    assert body["source"] == "Greenhouse" and body["company"] == "Acme Inc"
    assert body["role"] == "Site Reliability Engineer" and body["location"] == "Hyderabad"
    assert (body["min_ctc"], body["max_ctc"]) == (30, 45)
    assert {"Terraform", "Kubernetes", "Python"} <= set(body["skills"])


def test_lookup_uses_the_lever_api(auth_client: TestClient, pages: dict[str, str]):
    job_id = "0d4a7a8e-5f1c-4b8e-9a63-1c2d3e4f5a6b"
    pages[f"https://api.lever.co/v0/postings/globex/{job_id}"] = json.dumps(
        {
            "text": "Mobile Engineer",
            "categories": {"location": "Pune"},
            "workplaceType": "hybrid",
            "descriptionPlain": "Flutter and Dart, some Kotlin.",
            "lists": [{"text": "Requirements", "content": "<li>Swift</li>"}],
        }
    )
    body = auth_client.post(LINK, json={"url": f"https://jobs.lever.co/globex/{job_id}"}).json()
    assert body["source"] == "Lever" and body["company"] == "Globex" and body["work_mode"] == "hybrid"
    assert {"Flutter", "Dart", "Kotlin", "Swift"} <= set(body["skills"])


def test_lookup_is_rate_limited(
    auth_client: TestClient, pages: dict[str, str], monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(get_settings(), "link_lookups_per_hour", 2)
    for _ in range(2):
        auth_client.post(LINK, json={"url": "https://careers.acme.example/jobs/404"})
    assert auth_client.post(LINK, json={"url": "https://careers.acme.example/jobs/404"}).status_code == 429


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://localhost/",
        "http://user:pass@example.com/",
        "http://example.com:8080/",
        "file:///etc/passwd",
    ],
)
def test_fetch_refuses_unsafe_links(url: str):
    with pytest.raises(FetchError):
        fetch.fetch_page(url)


def test_company_from_applicant_tracking_urls():
    page = "<html><head><meta property='og:title' content='Platform Engineer'></head></html>"
    for url, company in [
        ("https://jobs.ashbyhq.com/acme-labs/123", "Acme Labs"),
        ("https://globex.wd5.myworkdayjobs.com/en-US/careers/job/1", "Globex"),
        ("https://jobs.smartrecruiters.com/Initech/7431", "Initech"),
    ]:
        draft = job_link.parse_page(url, page, [])
        assert (draft.company, draft.role) == (company, "Platform Engineer")


def test_the_title_naming_the_company_wins():
    page = """<html><head><title>Job Application for Backend Engineer, Orbit at GitLab</title>
    <meta property="og:title" content="Backend Engineer, Orbit"></head></html>"""
    draft = job_link.parse_page("https://job-boards.greenhouse.io/gitlab/jobs/1", page, [])
    assert (draft.company, draft.role) == ("GitLab", "Backend Engineer, Orbit")
