from fastapi.testclient import TestClient

JOBS = "/api/v1/jobs"


def test_create_job_returns_201_with_match_score(auth_client: TestClient, job_payload: dict):
    response = auth_client.post(JOBS, json=job_payload)

    assert response.status_code == 201
    body = response.json()
    assert body["id"] > 0
    assert body["company"] == "Acme"
    assert body["match_score"] == 98
    assert response.headers["X-Request-ID"]


def test_create_job_rejects_inverted_ctc_range(auth_client: TestClient, job_payload: dict):
    response = auth_client.post(JOBS, json={**job_payload, "min_ctc": 10, "max_ctc": 5})
    assert response.status_code == 422


def test_create_job_rejects_invalid_url(auth_client: TestClient, job_payload: dict):
    assert auth_client.post(JOBS, json={**job_payload, "source_url": "not-a-url"}).status_code == 422


def test_create_job_needs_only_company_and_role(auth_client: TestClient):
    response = auth_client.post(JOBS, json={"company": "Acme", "role": "Engineer", "skills": ["  ", ""]})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["skills"] == []
    assert body["match_score"] is None
    assert body["work_mode"] is None and body["min_ctc"] is None


def test_create_job_cleans_skills(auth_client: TestClient, job_payload: dict):
    response = auth_client.post(JOBS, json={**job_payload, "skills": [" Python ", "python", "Docker"]})
    assert response.json()["skills"] == ["Python", "Docker"]


def test_list_jobs_filters_searches_and_paginates(auth_client: TestClient, job_payload: dict):
    auth_client.post(JOBS, json=job_payload)
    auth_client.post(JOBS, json={**job_payload, "company": "Globex", "status": "saved", "skills": ["Go"]})
    auth_client.post(
        JOBS, json={**job_payload, "company": "Initech", "status": "applied", "skills": ["Rust"]}
    )

    applied = auth_client.get(JOBS, params={"status": "applied"}).json()
    assert applied["total"] == 2
    assert {job["company"] for job in applied["items"]} == {"Acme", "Initech"}

    by_skill = auth_client.get(JOBS, params={"search": "fastapi"}).json()
    assert [job["company"] for job in by_skill["items"]] == ["Acme"]

    page = auth_client.get(JOBS, params={"limit": 1, "offset": 1}).json()
    assert page["total"] == 3
    assert len(page["items"]) == 1


def test_search_treats_wildcards_literally(auth_client: TestClient, job_payload: dict):
    auth_client.post(JOBS, json=job_payload)
    assert auth_client.get(JOBS, params={"search": "%"}).json()["total"] == 0


def test_get_update_delete_lifecycle(auth_client: TestClient, job_payload: dict):
    job_id = auth_client.post(JOBS, json=job_payload).json()["id"]

    assert auth_client.get(f"{JOBS}/{job_id}").json()["company"] == "Acme"

    updated = auth_client.patch(
        f"{JOBS}/{job_id}", json={"status": "interview", "notes": "Round 1 on Monday"}
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "interview"
    assert updated.json()["company"] == "Acme"  # untouched fields are kept

    assert auth_client.delete(f"{JOBS}/{job_id}").status_code == 204
    assert auth_client.get(f"{JOBS}/{job_id}").status_code == 404


def test_update_validates_ctc_against_stored_values(auth_client: TestClient, job_payload: dict):
    job_id = auth_client.post(JOBS, json=job_payload).json()["id"]
    response = auth_client.patch(f"{JOBS}/{job_id}", json={"max_ctc": 3})
    assert response.status_code == 422
    assert "max_ctc" in response.json()["detail"]


def test_update_rejects_null_for_required_field(auth_client: TestClient, job_payload: dict):
    job_id = auth_client.post(JOBS, json=job_payload).json()["id"]
    assert auth_client.patch(f"{JOBS}/{job_id}", json={"company": None}).status_code == 422


def test_missing_job_returns_404(auth_client: TestClient):
    response = auth_client.patch(f"{JOBS}/999", json={"status": "offer"})
    assert response.status_code == 404
    assert response.json() == {"detail": "Job 999 not found"}


def test_analytics(auth_client: TestClient, job_payload: dict):
    auth_client.post(JOBS, json=job_payload)
    auth_client.post(JOBS, json={**job_payload, "status": "offer"})

    body = auth_client.get("/api/v1/analytics").json()
    assert body["total"] == 2
    assert body["active"] == 2  # an offer awaiting your answer is still active
    assert body["offers"] == 1
    assert body["response_rate"] == 50  # 1 of 2 applications got an answer
    assert body["pipeline"]["applied"] == 1
    assert body["pipeline"]["rejected"] == 0
