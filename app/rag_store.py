from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter
from pathlib import Path

from app.models import RagEvidence


TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]+")


class LocalVectorStore:
    """
    Small local vector store for the assignment demo.

    It avoids external infra. For production, swap this with pgvector, Qdrant,
    Weaviate, Pinecone, etc. The interface stays tiny on purpose.
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def rebuild_from_folder(self, folder: Path) -> int:
        self.clear()

        count = 0

        for path in sorted(folder.glob("*.md")):
            chunks = self._chunk(
                path.read_text(encoding="utf-8"),
                size=900,
                overlap=140,
            )

            for index, chunk in enumerate(chunks):
                self.add_document(
                    source=f"{path.name}#chunk-{index + 1}",
                    content=chunk,
                )

                count += 1

        return count

    def clear(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM chunks")
            conn.commit()

    def add_document(self, source: str, content: str) -> None:
        tokens = self._tokens(content)
        token_counts = dict(Counter(tokens))

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO chunks(source, content, token_counts)
                VALUES (?, ?, ?)
                """,
                (
                    source,
                    content,
                    json.dumps(token_counts),
                ),
            )
            conn.commit()

    def query(self, query: str, limit: int = 5) -> list[RagEvidence]:
        query_counts = Counter(self._tokens(query))

        if not query_counts:
            return []

        evidence: list[RagEvidence] = []

        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT source, content, token_counts FROM chunks"
            ).fetchall()

        for source, content, stored_counts in rows:
            doc_counts = Counter(json.loads(stored_counts))
            score = self._cosine(query_counts, doc_counts)

            if score > 0:
                evidence.append(
                    RagEvidence(
                        source=source,
                        content=content,
                        score=round(score, 4),
                    )
                )

        evidence.sort(
            key=lambda item: item.score,
            reverse=True,
        )

        return evidence[:limit]

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    content TEXT NOT NULL,
                    token_counts TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _tokens(self, text: str) -> list[str]:
        return [
            token.lower()
            for token in TOKEN_RE.findall(text)
        ]

    def _cosine(self, left: Counter[str], right: Counter[str]) -> float:
        shared = set(left) & set(right)
        numerator = sum(left[token] * right[token] for token in shared)

        left_norm = math.sqrt(
            sum(value * value for value in left.values())
        )

        right_norm = math.sqrt(
            sum(value * value for value in right.values())
        )

        if left_norm == 0 or right_norm == 0:
            return 0.0

        return numerator / (left_norm * right_norm)

    def _chunk(self, text: str, size: int, overlap: int) -> list[str]:
        clean = "\n".join(
            line.rstrip()
            for line in text.splitlines()
        ).strip()

        if len(clean) <= size:
            return [clean]

        chunks = []
        start = 0

        while start < len(clean):
            end = min(start + size, len(clean))
            chunks.append(clean[start:end].strip())

            if end == len(clean):
                break

            start = max(0, end - overlap)

        return chunks