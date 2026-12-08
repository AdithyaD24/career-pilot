"""CSV export and import."""

import csv
import io
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.services import csv_io

JOBS = "/api/v1/jobs"


def upload(client: TestClient, content: str | bytes, dry_run: bool = False) -> dict:
    data = content.encode() if isinstance(content, str) else content
    response = client.post(
        f"{JOBS}/import",
        params={"dry_run": str(dry_run).lower()},
        files={"file": ("jobs.csv", data, "text/csv")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_export_then_import_round_trips(auth_client: TestClient, client: TestClient):
    auth_client.post(
        JOBS,
        json={
            "company": "Acme",
            "role": "Backend Engineer",
            "status": "interview",
            "location": "Bengaluru",
            "work_mode": "hybrid",
            "min_ctc": 18,
            "max_ctc": 24,
            "skills": ["Python", "FastAPI"],
            "source_url": "https://acme.example/jobs/1",
            "notes": '=HYPERLINK("http://evil") should stay text',
            "follow_up_on": "2026-12-20",
        },
    )
    response = auth_client.get(f"{JOBS}/export")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    text = response.content.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert rows[0]["Stage"] == "Interview" and rows[0]["Skills"] == "Python; FastAPI"
    assert rows[0]["Work mode"] == "Hybrid" and rows[0]["Follow up on"] == "2026-12-20"
    assert rows[0]["Notes"].startswith("'=")  # never a live formula in Excel

    # Importing our own export into the same account: everything is a duplicate.
    report = upload(auth_client, response.content)
    assert report["duplicates"] == 1 and report["created"] == 0

    # Into a fresh account: the job comes back identical (the formula guard is undone).
    auth_client.cookies.clear()
    other = client.post(
        "/api/v1/auth/register",
        json={"email": "fresh@example.com", "full_name": "Fresh", "password": "correct-horse-battery"},
    )
    headers = {"Authorization": f"Bearer {other.json()['access_token']}"}
    client.cookies.clear()
    result = client.post(
        f"{JOBS}/import", files={"file": ("x.csv", response.content, "text/csv")}, headers=headers
    )
    assert result.json()["created"] == 1
    job = client.get(JOBS, headers=headers).json()["items"][0]
    assert job["status"] == "interview" and job["work_mode"] == "hybrid" and job["max_ctc"] == 24
    assert job["notes"] == '=HYPERLINK("http://evil") should stay text'


SPREADSHEET = """Company Name,Position,Status,City,Remote?,Salary,Tech Stack,Date Applied,Recruiter
Globex,Data Engineer,Interviewing,Pune,yes,"12,00,000","Spark, Airflow, SQL",05/11/2026,Asha
Initech,Frontend Developer,Wishlist,,,15-20 LPA,React | TypeScript,2026-11-20,
,Missing Company,Applied,,,,,,
Umbrella,QA Engineer,Daydreaming,,,,,,
Hooli,Platform Engineer,Applied,,,,,31/02/2026,
"""


def test_import_a_users_own_spreadsheet(auth_client: TestClient):
    preview = upload(auth_client, SPREADSHEET, dry_run=True)
    assert preview["dry_run"] and preview["total_rows"] == 5
    assert preview["ready"] == 2 and preview["created"] == 0 and preview["invalid"] == 3
    assert preview["unknown_columns"] == ["Recruiter"]
    assert [row["row"] for row in preview["errors"]] == [4, 5, 6]
    assert "company" in preview["errors"][0]["message"]
    assert "Daydreaming" in preview["errors"][1]["message"]
    assert auth_client.get(JOBS).json()["total"] == 0  # a dry run saves nothing

    result = upload(auth_client, SPREADSHEET)
    assert result["created"] == 2
    jobs = {job["company"]: job for job in auth_client.get(JOBS).json()["items"]}
    globex = jobs["Globex"]
    assert globex["status"] == "interview" and globex["work_mode"] == "remote" and globex["min_ctc"] == 12
    assert globex["skills"] == ["Spark", "Airflow", "SQL"]
    assert globex["created_at"].startswith("2026-11-05")  # the date applied is kept (day first)
    assert jobs["Initech"]["min_ctc"] == 15 and jobs["Initech"]["max_ctc"] == 20
    assert jobs["Initech"]["skills"] == ["React", "TypeScript"]

    # The history says where the job came from.
    events = auth_client.get(f"{JOBS}/{globex['id']}/events").json()
    assert events[0]["source"] == "import" and events[0]["created_at"].startswith("2026-11-05")


def test_import_rejects_files_it_cannot_read(auth_client: TestClient):
    def status_and_detail(content: bytes) -> tuple[int, str]:
        response = auth_client.post(f"{JOBS}/import", files={"file": ("x.csv", content, "text/csv")})
        return response.status_code, response.json().get("detail", "")

    assert status_and_detail(b"")[0] == 400
    status, detail = status_and_detail(b"Name,Email\nAda,ada@example.com\n")
    assert status == 400 and "Company and Role" in detail
    status, detail = status_and_detail(b"Company,Role\n" + b"Acme,Dev\n" * 2001)
    assert status == 400 and "2000 rows" in detail
    status, detail = status_and_detail(b"x" * (csv_io.MAX_FILE_BYTES + 10))
    assert status == 400 and "5 MB" in detail


def test_import_reads_semicolons_and_windows_encoding(auth_client: TestClient):
    content = "Company;Role;Stage;Location\nCafé Labs;Developer;Applied;Zürich\n".encode("cp1252")
    assert upload(auth_client, content)["created"] == 1
    job = auth_client.get(JOBS).json()["items"][0]
    assert job["company"] == "Café Labs" and job["location"] == "Zürich"


def test_import_template_downloads(auth_client: TestClient):
    response = auth_client.get(f"{JOBS}/import/template")
    assert response.status_code == 200 and response.text.startswith("Company,Role,Stage")
    assert upload(auth_client, response.text, dry_run=True)["ready"] == 1  # the example row is valid


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2026-12-08", date(2026, 12, 8)),
        ("2026-12-08T10:00:00Z", date(2026, 12, 8)),
        ("08/12/2026", date(2026, 12, 8)),
        ("12/25/2026", date(2026, 12, 25)),
        ("8.12.26", date(2026, 12, 8)),
        ("8 Dec 2026", date(2026, 12, 8)),
        ("December 8, 2026", date(2026, 12, 8)),
    ],
)
def test_parse_date(text: str, expected: date):
    assert csv_io.parse_date(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12", (12, None)),
        ("12 LPA", (12, None)),
        ("₹12-18 LPA", (12, 18)),
        ("12,00,000", (12, None)),
        ("1200000 - 1800000", (12, 18)),
        ("", (None, None)),
    ],
)
def test_parse_ctc(text: str, expected: tuple):
    assert csv_io.parse_ctc(text) == expected


def test_export_requires_login(client: TestClient):
    assert client.get(f"{JOBS}/export").status_code == 401
    assert client.post(f"{JOBS}/import", files={"file": ("x.csv", b"a", "text/csv")}).status_code == 401
