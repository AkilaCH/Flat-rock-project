from __future__ import annotations

import hashlib
from pathlib import Path

from app.config import Settings
from app.extraction import ContractExtractor
from app.models import EmailMeta, ProcessingResult
from app.rag_store import LocalVectorStore
from app.repository import IntakeRepository
from app.text_extractors import ExtractionError, extract_text
from app.validator import ContractPolicyValidator


class ContractIntakePipeline:
    def __init__(
        self,
        settings: Settings,
        extractor: ContractExtractor,
        vector_store: LocalVectorStore,
        validator: ContractPolicyValidator,
        repository: IntakeRepository,
    ) -> None:
        self.settings = settings
        self.extractor = extractor
        self.vector_store = vector_store
        self.validator = validator
        self.repository = repository

    async def process_attachment(
        self,
        meta: EmailMeta,
        filename: str,
        content_type: str,
        content: bytes,
    ) -> ProcessingResult:
        try:
            self._persist_upload(filename, content)

            text = extract_text(filename, content)

            extraction = await self.extractor.extract(text)

            evidence = self.vector_store.query(
                self._rag_query(
                    text=text,
                    supplier_name=extraction.supplier_name,
                ),
                limit=5,
            )

            decision = self.validator.validate(
                extraction=extraction,
                evidence=evidence,
            )

            document_id = self.repository.save_result(
                meta=meta,
                filename=filename,
                content_hash=hashlib.sha256(content).hexdigest(),
                extraction=extraction,
                decision=decision,
            )

            return ProcessingResult(
                document_id=document_id,
                filename=filename,
                status=decision.status,
                extraction=extraction,
                decision=decision,
            )

        except ExtractionError as exc:
            return ProcessingResult(
                filename=filename,
                status="failed",
                error=str(exc),
            )

        except Exception as exc:
            return ProcessingResult(
                filename=filename,
                status="failed",
                error=f"Unexpected processing error: {exc}",
            )

    def _rag_query(
        self,
        text: str,
        supplier_name: str | None,
    ) -> str:
        supplier = supplier_name or "unknown supplier"

        return (
            f"Supplier: {supplier}. Validate vendor approval status, payment terms, "
            f"renewal notice, liability cap, data residency, DPA requirements, "
            f"and policy conflicts.\n{text[:2500]}"
        )

    def _persist_upload(
        self,
        filename: str,
        content: bytes,
    ) -> Path:
        safe_name = "".join(
            ch
            for ch in Path(filename).name
            if ch.isalnum() or ch in "._- "
        ).strip()

        safe_name = safe_name or "attachment.bin"

        digest = hashlib.sha256(content).hexdigest()[:12]
        path = self.settings.upload_dir / f"{digest}-{safe_name}"

        path.write_bytes(content)

        return path