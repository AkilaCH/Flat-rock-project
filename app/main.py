from __future__ import annotations

import base64
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile

from app.config import Settings, get_settings
from app.extraction import ContractExtractor
from app.llm_client import OpenAICompatibleClient
from app.models import EmailMeta, EmailWebhookPayload, ProcessingResult
from app.pipeline import ContractIntakePipeline
from app.rag_store import LocalVectorStore
from app.repository import IntakeRepository
from app.validator import ContractPolicyValidator


class AppState:
    pipeline: ContractIntakePipeline | None = None
    repository: IntakeRepository | None = None
    vector_store: LocalVectorStore | None = None
    kb_chunks: int = 0


state = AppState()


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()

    vector_store = LocalVectorStore(settings.vector_db_path)
    state.kb_chunks = vector_store.rebuild_from_folder(settings.kb_dir)

    repository = IntakeRepository(settings.database_path)
    extractor = ContractExtractor(OpenAICompatibleClient(settings))
    validator = ContractPolicyValidator(settings)

    state.vector_store = vector_store
    state.repository = repository
    state.pipeline = ContractIntakePipeline(
        settings=settings,
        extractor=extractor,
        vector_store=vector_store,
        validator=validator,
        repository=repository,
    )

    yield


app = FastAPI(
    title="Contract Intake Agent",
    version="1.0.0",
    lifespan=lifespan,
)


def get_pipeline() -> ContractIntakePipeline:
    if state.pipeline is None:
        raise HTTPException(
            status_code=503,
            detail="Pipeline is not initialized",
        )

    return state.pipeline


def get_repository() -> IntakeRepository:
    if state.repository is None:
        raise HTTPException(
            status_code=503,
            detail="Repository is not initialized",
        )

    return state.repository


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]):
    return {
        "ok": True,
        "app": settings.app_name,
        "kb_chunks": state.kb_chunks,
        "llm_enabled": bool(settings.llm_api_key),
    }


@app.post("/webhooks/email", response_model=list[ProcessingResult])
async def email_webhook_multipart(
    pipeline: Annotated[ContractIntakePipeline, Depends(get_pipeline)],
    from_email: Annotated[str, Form()] = "unknown@example.com",
    subject: Annotated[str, Form()] = "No subject",
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    if not files:
        raise HTTPException(
            status_code=400,
            detail="At least one attachment is required",
        )

    meta = EmailMeta(
        from_email=from_email,
        subject=subject,
    )

    results: list[ProcessingResult] = []

    for upload in files:
        content = await upload.read()

        result = await pipeline.process_attachment(
            meta=meta,
            filename=upload.filename or "attachment.bin",
            content_type=upload.content_type or "application/octet-stream",
            content=content,
        )

        results.append(result)

    return results


@app.post("/webhooks/email/json", response_model=list[ProcessingResult])
async def email_webhook_json(
    payload: EmailWebhookPayload,
    pipeline: Annotated[ContractIntakePipeline, Depends(get_pipeline)],
):
    meta = EmailMeta(
        from_email=payload.from_email,
        subject=payload.subject,
    )

    results: list[ProcessingResult] = []

    for attachment in payload.attachments:
        try:
            content = base64.b64decode(
                attachment.content_base64,
                validate=True,
            )

        except Exception as exc:
            results.append(
                ProcessingResult(
                    filename=attachment.filename,
                    status="failed",
                    error=f"Invalid base64 attachment: {exc}",
                )
            )
            continue

        result = await pipeline.process_attachment(
            meta=meta,
            filename=attachment.filename,
            content_type=attachment.content_type,
            content=content,
        )

        results.append(result)

    return results


@app.get("/documents")
def documents(
    repo: Annotated[IntakeRepository, Depends(get_repository)],
    limit: int = 50,
):
    return repo.list_documents(limit=limit)


@app.get("/contracts")
def contracts(
    repo: Annotated[IntakeRepository, Depends(get_repository)],
    limit: int = 50,
):
    return repo.list_contracts(limit=limit)


@app.get("/reviews")
def reviews(
    repo: Annotated[IntakeRepository, Depends(get_repository)],
    limit: int = 50,
):
    return repo.list_reviews(limit=limit)