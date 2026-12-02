from app.llm import ChatMessage
from app.rag import INSUFFICIENT_MESSAGE, validate_citations
from app.prompts import INSUFFICIENT_SENTINEL

from .conftest import FakeLLM, make_service


def test_retrieval_finds_expected_document(service):
    hits = service.store.search("minimum amount for a bank guarantee", top_k=4)
    assert hits[0].filename == "trade-finance-faq.md"
    assert "RM 5,000" in hits[0].text


def test_validate_citations_drops_labels_that_do_not_exist():
    text, used = validate_citations("Fact one [S1]. Invented fact [S9].", n_sources=4)
    assert used == {"S1"}
    assert "[S9]" not in text and "[S1]" in text


def test_llm_answer_is_grounded_and_citations_marked(settings):
    llm = FakeLLM("The minimum bank guarantee is RM 5,000 [S1].")
    svc = make_service(settings, llm)
    r = svc.rag.answer("What is the minimum amount for a bank guarantee?")
    assert r.status == "answered" and r.mode == "llm" and r.grounded
    assert [c.label for c in r.citations if c.cited] == ["S1"]
    system, user = llm.calls[-1][0], llm.calls[-1][-1]
    assert "Answer ONLY with facts" in system.content
    assert "[S1]" in user.content and "QUESTION:" in user.content


def test_answer_without_valid_citation_is_flagged_ungrounded(settings):
    svc = make_service(settings, FakeLLM("Probably RM 5,000 [S7]."))
    r = svc.rag.answer("What is the minimum amount for a bank guarantee?")
    assert r.status == "answered" and r.grounded is False
    assert not any(c.cited for c in r.citations)


def test_llm_sentinel_becomes_insufficient_information(settings):
    svc = make_service(settings, FakeLLM(INSUFFICIENT_SENTINEL))
    r = svc.rag.answer("What is the minimum amount for a bank guarantee?")
    assert r.status == "insufficient_information"
    assert r.answer == INSUFFICIENT_MESSAGE


def test_citation_format_variants_are_normalised():
    text, used = validate_citations("Fact [Source: S1]. More (S2, S3). Bad [Sources: S9].", n_sources=4)
    assert used == {"S1", "S2", "S3"}
    assert "[S1]" in text and "[S2][S3]" in text and "S9" not in text


def test_sentinel_variants_are_detected():
    from app.rag import is_insufficient

    for raw in ["INSUFFICIENT_INFORMATION", "INSUFFICIENT INFORMATION", "Insufficient information.", "**insufficient-information**", ""]:
        assert is_insufficient(raw), raw
    assert not is_insufficient("The minimum is RM 5,000 [S1]. Where information is insufficient information, escalate.")


def test_relevance_gate_skips_llm_call(settings):
    settings.min_relevance = 0.99
    llm = FakeLLM()
    svc = make_service(settings, llm)
    r = svc.rag.answer("Who won the football world cup?")
    assert r.status == "insufficient_information"
    assert llm.calls == []  # no tokens spent on unanswerable questions


def test_llm_outage_returns_error_with_sources(settings):
    svc = make_service(settings, FakeLLM(fail=True))
    r = svc.rag.answer("What is the minimum amount for a bank guarantee?")
    assert r.status == "error" and r.citations and "unavailable" in r.answer


def test_follow_up_question_is_rewritten_with_llm(settings):
    llm = FakeLLM()
    svc = make_service(settings, llm)
    history = [ChatMessage("user", "Tell me about bank guarantees"), ChatMessage("assistant", "A BG is ...")]
    q = svc.rag.build_search_query("and the minimum?", history)
    assert q.startswith("rewritten standalone query")


def test_follow_up_heuristic_without_llm(service):
    history = [ChatMessage("user", "Tell me about bank guarantees"), ChatMessage("assistant", "...")]
    assert service.rag.build_search_query("minimum?", history) == "Tell me about bank guarantees minimum?"


def test_extractive_mode_answers_with_citations(service):
    r = service.rag.answer("What is the minimum amount for a bank guarantee?")
    assert r.mode == "extractive" and r.status == "answered"
    assert "RM 5,000" in r.answer and r.grounded
