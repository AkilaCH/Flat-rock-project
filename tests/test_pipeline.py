from __future__ import annotations

import asyncio
from pathlib import Path

from app.config import Settings
from app.extraction import ContractExtractor
from app.llm_client import OpenAICompatibleClient
from app.models import EmailMeta
from app.pipeline import ContractIntakePipeline
from app.rag_store import LocalVectorStore
from app.repository import IntakeRepository
from app.validator import ContractPolicyValidator


def build_pipeline(tmp_path: Path) -> ContractIntakePipeline:
    settings = Settings(
        database_path=tmp_path / "intake.db",
        vector_db_path=tmp_path / "vector.db",
        upload_dir=tmp_path / "uploads",
        kb_dir=Path("kb"),
        llm_api_key=None,
    )

    settings.upload_dir.mkdir(
        parents=True,
        exist_ok=True,
    )

    vector_store = LocalVectorStore(settings.vector_db_path)
    vector_store.rebuild_from_folder(settings.kb_dir)

    return ContractIntakePipeline(
        settings=settings,
        extractor=ContractExtractor(OpenAICompatibleClient(settings)),
        vector_store=vector_store,
        validator=ContractPolicyValidator(settings),
        repository=IntakeRepository(settings.database_path),
    )


def test_clean_contract_is_stored(tmp_path: Path) -> None:
    pipeline = build_pipeline(tmp_path)
    content = Path("samples/contract_clean.txt").read_bytes()

    result = asyncio.run(
        pipeline.process_attachment(
            meta=EmailMeta(
                from_email="qa@example.com",
                subject="Clean contract",
            ),
            filename="contract_clean.txt",
            content_type="text/plain",
            content=content,
        )
    )

    assert result.status == "stored"
    assert result.extraction is not None
    assert result.extraction.supplier_name == "Northwind Analytics Ltd"
    assert result.decision is not None
    assert result.decision.routed_to == "contracts_db"


def test_ambiguous_contract_goes_to_review(tmp_path: Path) -> None:
    pipeline = build_pipeline(tmp_path)
    content = Path("samples/contract_ambiguous.csv").read_bytes()

    result = asyncio.run(
        pipeline.process_attachment(
            meta=EmailMeta(
                from_email="qa@example.com",
                subject="Ambiguous contract",
            ),
            filename="contract_ambiguous.csv",
            content_type="text/csv",
            content=content,
        )
    )

    assert result.status == "needs_review"
    assert result.decision is not None
    assert result.decision.flags


def test_bad_file_is_handled(tmp_path: Path) -> None:
    pipeline = build_pipeline(tmp_path)

    result = asyncio.run(
        pipeline.process_attachment(
            meta=EmailMeta(
                from_email="qa@example.com",
                subject="Bad file",
            ),
            filename="scan.png",
            content_type="image/png",
            content=b"not really an image",
        )
    )

    assert result.status == "failed"
    assert result.error is not None
    assert "Unsupported attachment type" in result.error