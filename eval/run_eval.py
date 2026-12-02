"""Offline evaluation of the BankAssist RAG pipeline.

Metrics
-------
Retrieval (answerable questions)
  hit@1, hit@k   expected source document is ranked 1st / within top-k
  MRR            mean reciprocal rank of the expected document
Relevance gate
  answer rate          answerable questions that were answered (not abstained)
  abstention rate      unanswerable questions correctly refused (hallucination handling)
Answer quality (answerable questions that were answered)
  answer correctness   every expected fact string appears in the answer
  citation accuracy    share of cited sources that come from the expected document
  groundedness         answers that carry at least one valid citation
Latency
  p50 / p95 end-to-end milliseconds

Usage
-----
  python eval/run_eval.py                      # uses LLM_PROVIDER from env (.env)
  python eval/run_eval.py --provider extractive
  python eval/run_eval.py --sweep              # tune gate thresholds on the 'tune' split
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def load_golden() -> list[dict]:
    return [json.loads(l) for l in (ROOT / "eval" / "golden_set.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def pct(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    return round(v[max(0, min(len(v) - 1, round(p / 100 * (len(v) - 1))))], 1)


def build_service(provider: str | None):
    if provider:
        os.environ["LLM_PROVIDER"] = provider
    os.environ["BANKASSIST_DATA_DIR"] = tempfile.mkdtemp(prefix="bankassist-eval-")
    from app.config import Settings
    from app.embeddings import FastEmbedEmbedder
    from app.llm import build_provider
    from app.service import BankAssistService

    s = Settings()
    svc = BankAssistService(s, FastEmbedEmbedder(s.embedding_model), build_provider(s))
    svc.seed_knowledge_base()
    return svc


def sweep(svc, golden: list[dict]) -> dict:
    """Grid-search the gate thresholds on the tune split using retrieval only."""
    rows = []
    for g in golden:
        chunks = svc.store.search(g["question"], top_k=svc.s.top_k, alpha=svc.s.hybrid_alpha)
        top = max((c.dense_score for c in chunks), default=0.0)
        rows.append((g, top, svc.rag.query_coverage(g["question"], chunks)))

    def score(split: str, lo: float, hi: float, cov: float) -> dict:
        sel = [r for r in rows if r[0]["split"] == split]
        ans = [r for r in sel if r[0]["answerable"]]
        una = [r for r in sel if not r[0]["answerable"]]
        ok = lambda t, c: t >= hi or (t >= lo and c >= cov)  # noqa: E731
        tpr = sum(ok(t, c) for _, t, c in ans) / len(ans)
        tnr = sum(not ok(t, c) for _, t, c in una) / len(una)
        return {"answer_rate": round(tpr, 3), "abstention_rate": round(tnr, 3), "balanced": round((tpr + tnr) / 2, 3)}

    grid = itertools.product([0.55, 0.58, 0.60, 0.62, 0.65, 0.68], [0.72, 0.75, 0.78, 0.80, 0.85], [0.34, 0.4, 0.5, 0.6])
    best = max(grid, key=lambda p: (score("tune", *p)["balanced"], -p[1]))
    return {
        "best_params": {"min_relevance": best[0], "high_relevance": best[1], "min_coverage": best[2]},
        "tune": score("tune", *best),
        "test": score("test", *best),
        "current": {"params": [svc.s.min_relevance, svc.s.high_relevance, svc.s.min_coverage],
                    "tune": score("tune", svc.s.min_relevance, svc.s.high_relevance, svc.s.min_coverage),
                    "test": score("test", svc.s.min_relevance, svc.s.high_relevance, svc.s.min_coverage)},
        "per_question": [{"id": g["id"], "answerable": g["answerable"], "top_dense": round(t, 4), "coverage": round(c, 3)} for g, t, c in rows],
    }


def evaluate(svc, golden: list[dict]) -> dict:
    per_q = []
    for g in golden:
        t0 = time.perf_counter()
        r = svc.rag.answer(g["question"])
        wall = (time.perf_counter() - t0) * 1000
        files = [c.filename for c in r.citations]
        rec = {
            "id": g["id"], "split": g["split"], "question": g["question"], "answerable": g["answerable"],
            "status": r.status, "top_dense": r.top_score, "coverage": r.coverage, "latency_ms": round(wall, 1),
            "answer": r.answer,
        }
        if g["answerable"]:
            exp = g["expected_doc"]
            rank = files.index(exp) + 1 if exp in files else None
            cited = [c.filename for c in r.citations if c.cited]
            answered = r.status == "answered"
            rec.update(
                hit1=rank == 1, hitk=rank is not None, rr=(1 / rank) if rank else 0.0,
                answered=answered,
                correct=answered and all(f.lower() in r.answer.lower() for f in g["expected_facts"]),
                grounded=answered and r.grounded,
                citation_precision=(sum(f == exp for f in cited) / len(cited)) if cited else None,
            )
        per_q.append(rec)

    def summarise(rows: list[dict]) -> dict:
        ans = [r for r in rows if r["answerable"]]
        una = [r for r in rows if not r["answerable"]]
        answered = [r for r in ans if r["answered"]]
        precs = [r["citation_precision"] for r in answered if r["citation_precision"] is not None]
        lat = [r["latency_ms"] for r in rows]
        return {
            "n_answerable": len(ans), "n_unanswerable": len(una),
            "retrieval_hit_at_1": round(sum(r["hit1"] for r in ans) / len(ans), 3),
            "retrieval_hit_at_k": round(sum(r["hitk"] for r in ans) / len(ans), 3),
            "retrieval_mrr": round(sum(r["rr"] for r in ans) / len(ans), 3),
            "answer_rate": round(len(answered) / len(ans), 3),
            "abstention_rate_unanswerable": round(sum(r["status"] == "insufficient_information" for r in una) / len(una), 3) if una else None,
            "answer_correctness": round(sum(r["correct"] for r in ans) / len(ans), 3),
            "answer_correctness_when_answered": round(sum(r["correct"] for r in answered) / len(answered), 3) if answered else None,
            "citation_precision": round(sum(precs) / len(precs), 3) if precs else None,
            "groundedness": round(sum(r["grounded"] for r in answered) / len(answered), 3) if answered else None,
            "errors": sum(r["status"] == "error" for r in rows),
            "latency_p50_ms": pct(lat, 50), "latency_p95_ms": pct(lat, 95),
        }

    return {
        "all": summarise(per_q),
        "tune": summarise([r for r in per_q if r["split"] == "tune"]),
        "test": summarise([r for r in per_q if r["split"] == "test"]),
        "per_question": per_q,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--provider", help="override LLM_PROVIDER (extractive|openai|azure|ollama)")
    ap.add_argument("--sweep", action="store_true", help="grid-search gate thresholds")
    args = ap.parse_args()

    golden = load_golden()
    svc = build_service(args.provider)
    out_dir = ROOT / "eval" / "results"
    out_dir.mkdir(parents=True, exist_ok=True)

    if args.sweep:
        res = sweep(svc, golden)
        (out_dir / "gate_sweep.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        print(json.dumps({k: v for k, v in res.items() if k != "per_question"}, indent=2))
        return

    res = evaluate(svc, golden)
    meta = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "mode": svc.rag.mode,
        "provider": svc.rag.llm.name if svc.rag.llm else None,
        "model": svc.rag.llm.model if svc.rag.llm else None,
        "embedding_model": svc.embedder.name,
        "chunks": svc.store.size,
        "params": {"top_k": svc.s.top_k, "min_relevance": svc.s.min_relevance, "high_relevance": svc.s.high_relevance,
                   "min_coverage": svc.s.min_coverage, "hybrid_alpha": svc.s.hybrid_alpha},
    }
    label = svc.rag.mode if not svc.rag.llm else f"llm-{svc.rag.llm.model.replace('/', '_').replace(':', '_')}"
    (out_dir / f"{label}.json").write_text(json.dumps({"meta": meta, **res}, indent=2), encoding="utf-8")
    print(json.dumps({"meta": meta, "all": res["all"], "test": res["test"]}, indent=2))
    for r in res["per_question"]:
        bad = (r["answerable"] and not r.get("correct")) or (not r["answerable"] and r["status"] != "insufficient_information")
        if bad:
            print(f"  MISS {r['id']} status={r['status']} top={r['top_dense']} cov={r['coverage']} :: {r['question']}")


if __name__ == "__main__":
    main()
