from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from app.models import ContractExtraction, EmailMeta, RoutingDecision


class IntakeRepository:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def save_result(
        self,
        meta: EmailMeta,
        filename: str,
        content_hash: str,
        extraction: ContractExtraction,
        decision: RoutingDecision,
    ) -> int:
        extraction_json = extraction.model_dump(mode="json")
        decision_json = decision.model_dump(mode="json")

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO documents(
                    filename,
                    source_email,
                    subject,
                    content_hash,
                    status,
                    extracted_json,
                    decision_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    filename,
                    meta.from_email,
                    meta.subject,
                    content_hash,
                    decision.status,
                    json.dumps(extraction_json),
                    json.dumps(decision_json),
                ),
            )

            document_id = int(cursor.lastrowid)

            if decision.status == "stored":
                conn.execute(
                    """
                    INSERT INTO contracts(
                        document_id,
                        supplier_name,
                        counterparty_name,
                        effective_date,
                        termination_date,
                        value_amount,
                        value_currency,
                        payment_terms_days,
                        governing_law,
                        data_residency
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document_id,
                        extraction.supplier_name,
                        extraction.counterparty_name,
                        extraction.effective_date,
                        extraction.termination_date,
                        extraction.contract_value.amount,
                        extraction.contract_value.currency,
                        extraction.payment_terms_days,
                        extraction.governing_law,
                        extraction.data_residency,
                    ),
                )

            else:
                conn.execute(
                    """
                    INSERT INTO review_queue(
                        document_id,
                        routed_to,
                        flags,
                        reason
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        document_id,
                        decision.routed_to,
                        json.dumps(decision.flags),
                        decision.reason,
                    ),
                )

            conn.commit()

            return document_id

    def list_documents(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._query(
            """
            SELECT
                id,
                filename,
                source_email,
                subject,
                status,
                created_at,
                extracted_json,
                decision_json
            FROM documents
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
            parse_json={
                "extracted_json",
                "decision_json",
            },
        )

    def list_contracts(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._query(
            "SELECT * FROM contracts ORDER BY id DESC LIMIT ?",
            (limit,),
        )

    def list_reviews(self, limit: int = 50) -> list[dict[str, Any]]:
        return self._query(
            """
            SELECT
                review_queue.*,
                documents.filename,
                documents.source_email,
                documents.subject
            FROM review_queue
            JOIN documents
                ON documents.id = review_queue.document_id
            ORDER BY review_queue.id DESC
            LIMIT ?
            """,
            (limit,),
            parse_json={"flags"},
        )

    def _query(
        self,
        sql: str,
        values: tuple[Any, ...],
        parse_json: set[str] | None = None,
    ) -> list[dict[str, Any]]:
        parse_json = parse_json or set()

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(sql, values).fetchall()

        output = []

        for row in rows:
            item = dict(row)

            for key in parse_json:
                if key in item and item[key]:
                    item[key] = json.loads(item[key])

            output.append(item)

        return output

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    source_email TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    extracted_json TEXT NOT NULL,
                    decision_json TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS contracts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    supplier_name TEXT,
                    counterparty_name TEXT,
                    effective_date TEXT,
                    termination_date TEXT,
                    value_amount REAL,
                    value_currency TEXT,
                    payment_terms_days INTEGER,
                    governing_law TEXT,
                    data_residency TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(document_id) REFERENCES documents(id)
                )
                """
            )

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS review_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER NOT NULL,
                    routed_to TEXT NOT NULL,
                    flags TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(document_id) REFERENCES documents(id)
                )
                """
            )

            conn.commit()