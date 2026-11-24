from fastapi import FastAPI

app = FastAPI(
    title="PayLink API",
    version="0.1.0",
    description="Phase 1 application skeleton for the PayLink bill-payment backend.",
)


@app.get("/", tags=["Root"])
def root() -> dict[str, str]:
    return {"message": "PayLink API is running"}


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Application liveness endpoint.

    PostgreSQL readiness is checked by Docker Compose through the database
    service healthcheck. Database access logic will be added in Phase 2.
    """
    return {
        "status": "healthy",
        "application": "PayLink",
    }
