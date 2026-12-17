from __future__ import annotations

import uuid

from fastapi.testclient import TestClient

from tests.helpers import (
    finish_active_jobs,
    get_audit_actions,
    get_document_row,
    get_latest_job,
)

API = "/api/v1"


def _title(label: str) -> str:
    return f"TEST-{label}-{uuid.uuid4()}"


def _content() -> str:
    return (
        f"Política de devoluciones de prueba {uuid.uuid4()}\n\n"
        "El cliente dispone de 30 días naturales para devolver el pedido.\n\n"
        "Los reembolsos se procesan en un plazo de cinco días laborables."
    )


def upload_document(
    client: TestClient,
    headers: dict[str, str],
    *,
    content: str | bytes | None = None,
    filename: str = "test.txt",
    title: str | None = None,
    department: str = "soporte",
    sensitivity: str = "internal",
    allowed_roles: str = '["support_agent","cs_manager"]',
    mime_type: str = "text/plain",
):
    payload = content if content is not None else _content()
    body = payload.encode("utf-8") if isinstance(payload, str) else payload
    return client.post(
        f"{API}/documents",
        headers=headers,
        files={"file": (filename, body, mime_type)},
        data={
            "title": title or _title("doc"),
            "department": department,
            "sensitivity": sensitivity,
            "allowed_roles": allowed_roles,
        },
    )


def test_documents_require_knowledge_admin_role(
    client: TestClient, support_headers: dict[str, str]
) -> None:
    response = upload_document(client, support_headers)
    assert response.status_code == 403
    assert response.json()["code"] == "FORBIDDEN"

    listing = client.get(f"{API}/documents", headers=support_headers)
    assert listing.status_code == 403
    assert listing.json()["code"] == "FORBIDDEN"


def test_upload_txt_creates_document_and_ingestion_job(
    client: TestClient, knowledge_headers: dict[str, str]
) -> None:
    title = _title("upload")
    response = upload_document(
        client, knowledge_headers, title=title, allowed_roles='["support_agent"]'
    )
    assert response.status_code == 202, response.text

    body = response.json()
    assert body["status"] == "pending"
    assert response.headers["Location"] == f"{API}/documents/{body['id']}"

    document = get_document_row(body["id"])
    assert document is not None
    assert document["title"] == title
    assert document["status"] == "pending"
    assert document["mime_type"] == "text/plain"
    assert document["size_bytes"] > 0
    assert document["allowed_roles"] == ["support_agent"]

    job = get_latest_job(body["id"])
    assert job is not None
    assert job["status"] == "pending"
    assert job["job_type"] == "ingest"

    actions = [event["action"] for event in get_audit_actions(body["id"])]
    assert "document.uploaded" in actions


def test_duplicate_content_returns_409_with_existing_id(
    client: TestClient, knowledge_headers: dict[str, str]
) -> None:
    content = _content()
    first = upload_document(client, knowledge_headers, content=content)
    assert first.status_code == 202

    second = upload_document(client, knowledge_headers, content=content, filename="copia.txt")
    assert second.status_code == 409
    body = second.json()
    assert body["code"] == "DUPLICATE_DOCUMENT"
    assert body["details"]["existing_id"] == first.json()["id"]


def test_unsupported_extension_returns_415(
    client: TestClient, knowledge_headers: dict[str, str]
) -> None:
    response = upload_document(
        client,
        knowledge_headers,
        filename="datos.csv",
        content="a,b\n1,2\n",
        mime_type="text/csv",
    )
    assert response.status_code == 415
    assert response.json()["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_corrupt_pdf_returns_422(client: TestClient, knowledge_headers: dict[str, str]) -> None:
    response = upload_document(
        client,
        knowledge_headers,
        filename="roto.pdf",
        content=b"esto no es un pdf",
        mime_type="application/pdf",
    )
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_DOCUMENT"


def test_invalid_metadata_returns_400(
    client: TestClient, knowledge_headers: dict[str, str]
) -> None:
    response = upload_document(client, knowledge_headers, allowed_roles="[]")
    assert response.status_code == 400
    assert response.json()["code"] == "VALIDATION_ERROR"

    invalid_json = upload_document(client, knowledge_headers, allowed_roles="no-es-json")
    assert invalid_json.status_code == 400
    assert invalid_json.json()["code"] == "VALIDATION_ERROR"


def test_list_documents_filters_by_department(
    client: TestClient, knowledge_headers: dict[str, str]
) -> None:
    department = f"dep-{uuid.uuid4().hex[:8]}"
    created = upload_document(client, knowledge_headers, department=department)
    assert created.status_code == 202

    response = client.get(
        f"{API}/documents",
        headers=knowledge_headers,
        params={"department": department, "limit": 100, "offset": 0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1
    assert body["limit"] == 100
    assert body["items"][0]["id"] == created.json()["id"]


def test_patch_acl_updates_document_and_audits_old_new(
    client: TestClient, knowledge_headers: dict[str, str]
) -> None:
    created = upload_document(client, knowledge_headers, allowed_roles='["support_agent"]')
    document_id = created.json()["id"]

    response = client.patch(
        f"{API}/documents/{document_id}",
        headers=knowledge_headers,
        json={"allowed_roles": ["cs_manager"], "sensitivity": "confidential"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["allowed_roles"] == ["cs_manager"]
    assert body["sensitivity"] == "confidential"

    event = next(
        event
        for event in get_audit_actions(document_id)
        if event["action"] == "document.acl_changed"
    )
    assert event["metadata"]["old"]["allowed_roles"] == ["support_agent"]
    assert event["metadata"]["new"]["allowed_roles"] == ["cs_manager"]


def test_delete_archives_document(client: TestClient, knowledge_headers: dict[str, str]) -> None:
    created = upload_document(client, knowledge_headers)
    document_id = created.json()["id"]

    response = client.delete(f"{API}/documents/{document_id}", headers=knowledge_headers)
    assert response.status_code == 204

    document = get_document_row(document_id)
    assert document is not None
    assert document["status"] == "archived"
    assert document["archived_at"] is not None

    actions = [event["action"] for event in get_audit_actions(document_id)]
    assert "document.archived" in actions


def test_reindex_conflicts_with_active_job(
    client: TestClient, knowledge_headers: dict[str, str]
) -> None:
    created = upload_document(client, knowledge_headers)
    document_id = created.json()["id"]

    conflict = client.post(f"{API}/documents/{document_id}/reindex", headers=knowledge_headers)
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "INGESTION_IN_PROGRESS"

    finish_active_jobs(document_id)

    accepted = client.post(f"{API}/documents/{document_id}/reindex", headers=knowledge_headers)
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["status"] == "pending"

    job = get_latest_job(document_id)
    assert job is not None
    assert job["job_type"] == "reindex"
    assert job["status"] == "pending"


def test_reindex_rejects_archived_document(
    client: TestClient, knowledge_headers: dict[str, str]
) -> None:
    created = upload_document(client, knowledge_headers)
    document_id = created.json()["id"]

    archived = client.delete(f"{API}/documents/{document_id}", headers=knowledge_headers)
    assert archived.status_code == 204
    finish_active_jobs(document_id)

    rejected = client.post(f"{API}/documents/{document_id}/reindex", headers=knowledge_headers)
    assert rejected.status_code == 409
    assert rejected.json()["code"] == "DOCUMENT_ARCHIVED"

    job = get_latest_job(document_id)
    assert job is not None
    assert job["job_type"] != "reindex"
