from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.config import get_settings
from app.rag_store import LocalVectorStore


if __name__ == "__main__":
    settings = get_settings()
    store = LocalVectorStore(settings.vector_db_path)
    count = store.rebuild_from_folder(settings.kb_dir)

    print(
        f"Seeded {count} knowledge-base chunks into {settings.vector_db_path}"
    )