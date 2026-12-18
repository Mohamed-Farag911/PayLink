from fastapi.testclient import TestClient

from mocks.main import app

client = TestClient(app)


def test_aquaco_rejects_document_type_declarations() -> None:
    response = client.post(
        "/aquaco/soap",
        content='<!DOCTYPE Envelope [<!ENTITY value "expanded">]><Envelope />',
    )

    assert response.status_code == 400
    assert response.json() == {
        "detail": "Document type declarations are not allowed"
    }
