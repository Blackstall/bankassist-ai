from app import prebuilt
from app.config import Settings
from app.embeddings import HashingEmbedder
from app.service import BankAssistService

from .conftest import KB


def _settings(data_dir, index_dir, model="hashing-512"):
    s = Settings()
    s.data_dir, s.kb_dir, s.prebuilt_dir, s.embedding_model = data_dir, KB, index_dir, model
    return s


class NoDocumentEmbedding(HashingEmbedder):
    def embed_documents(self, texts):
        raise AssertionError("seed documents were embedded again")


def test_fresh_start_uses_prebuilt_index(tmp_path):
    index = tmp_path / "index"
    built = prebuilt.build(_settings(tmp_path / "x", index), HashingEmbedder(), index)
    s = _settings(tmp_path / "data", index)
    assert built > 0 and prebuilt.restore(s)
    svc = BankAssistService(s, NoDocumentEmbedding(), None)
    assert svc.seed_knowledge_base() == 0
    assert len(svc.list_documents()) == built and svc.store.size > 0


def test_existing_data_is_never_overwritten(tmp_path):
    index = tmp_path / "index"
    prebuilt.build(_settings(tmp_path / "x", index), HashingEmbedder(), index)
    s = _settings(tmp_path / "data", index)
    s.data_dir.mkdir()
    s.db_path.write_bytes(b"existing")
    assert not prebuilt.restore(s)
    assert s.db_path.read_bytes() == b"existing"


def test_index_from_another_model_is_ignored(tmp_path):
    index = tmp_path / "index"
    prebuilt.build(_settings(tmp_path / "x", index), HashingEmbedder(), index)
    assert not prebuilt.restore(_settings(tmp_path / "data", index, model="another-model"))
