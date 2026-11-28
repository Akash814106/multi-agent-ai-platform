"""Summarize saved public benchmark results without opening a database/model."""

import argparse
from collections import Counter
import json
from pathlib import Path


def classify(row, threshold):
    if row["error"]:
        return "query_error"
    if not row["relevant"]:
        return "unanswerable_in_original_paragraph"
    if row["default_metrics"]["hit@5"]:
        return "default_hit"
    if row["extended_metrics"]["recall@10"]:
        return "found_with_ten_candidates"
    relevant_candidates = [candidate for candidate in row["raw_candidates"]
                           if set(candidate["ids"]) & row["relevant"].keys()]
    if not relevant_candidates:
        return "outside_raw_ten_chunk_pool"
    if all(candidate["distance"] > threshold for candidate in relevant_candidates):
        return "extended_threshold_blocks_recovery"
    return "extended_budget_blocks_recovery"


def analyze(summary, rows):
    positives = [row for row in rows if row["relevant"]]
    return {
        "queries": len(rows), "answerable": len(positives),
        "failure_categories": dict(Counter(classify(row, summary["config"]["threshold"]) for row in rows)),
        "raw_first_candidate_contains_query_id": sum(bool(row.get("raw_candidates"))
            and row["id"] in row["raw_candidates"][0]["ids"] for row in rows),
        "mean_default_unique_documents": sum(len(row.get("default_ranking", [])) for row in rows) / len(rows),
        "mean_extended_unique_documents": sum(len(row.get("extended_ranking", [])) for row in rows) / len(rows),
        "mean_raw_unique_documents": sum(len({docid for candidate in row.get("raw_candidates", []) for docid in candidate["ids"]}) for row in rows) / len(rows),
        "default_misses": sum(not row["default_metrics"]["hit@5"] for row in positives),
        "raw_ten_pool_misses": sum(not row["raw_metrics"]["recall@10"] for row in positives),
        "extended_origin_hit_but_answer_span_absent": sum(bool(row["extended_metrics"]["recall@10"])
            and row.get("answer_span_in_origin_excerpt") is False for row in positives),
    }


def example_rows(summary, rows, maximum=12):
    # Representative categories, then fill with stable-ID ordered weak cases.
    selected, used = [], set()
    for category in ("outside_raw_ten_chunk_pool", "extended_threshold_blocks_recovery", "extended_budget_blocks_recovery",
                     "found_with_ten_candidates", "default_hit"):
        candidates = [row for row in rows if classify(row, summary["config"]["threshold"]) == category
                      and row["relevant"] and (category != "default_hit" or row["default_metrics"]["recall@1"] == 0)]
        for row in candidates[:3]:
            selected.append(row)
            used.add(row["id"])
    for row in rows:
        if len(selected) >= maximum:
            break
        if row["id"] not in used and row["relevant"] and row["default_metrics"]["recall@1"] == 0:
            selected.append(row)
            used.add(row["id"])
    lines = ["| Query ID / short excerpt | Official relevant source | Default first source | Relevant rank in raw pool | Observed weakness |",
             "|---|---|---|---:|---|"]
    for row in selected[:maximum]:
        raw_ids = list(dict.fromkeys(docid for candidate in row.get("raw_candidates", []) for docid in candidate["ids"]))
        rank = next((i + 1 for i, key in enumerate(raw_ids) if key in row["relevant"]), "miss")
        question = " ".join(row["question"].split()[:9]).replace("|", "/") + " …"
        first = (row.get("default_ranking") or ["none"])[0]
        category = classify(row, summary["config"]["threshold"]).replace("_", " ")
        if category == "default hit":
            category = "relevant source below rank 1"
        lines.append(f"| `{row['id']}` — {question} | `{', '.join(row['relevant'])}` | `{first}` | {rank} | {category} |")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("summary", type=Path)
    args = parser.parse_args()
    summary = json.loads(args.summary.read_text(encoding="utf-8"))
    rows = [json.loads(line) for line in Path(summary["query_results"]).read_text(encoding="utf-8").splitlines()]
    result = analyze(summary, rows)
    print(json.dumps(result, indent=2))
    print(example_rows(summary, rows))


if __name__ == "__main__":
    main()
