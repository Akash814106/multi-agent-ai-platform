"""Pure evaluator tests: no model, application imports, or network calls."""

import json
import io
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

from backend.evaluation.large_scale import CaptureQuery, CorpusRecords, aggregate, latency, load_arguana, load_squad, metrics, resources, run, unique_ids


class MetricTests(unittest.TestCase):
    def test_known_ranks_and_fixed_precision_denominator(self):
        result = metrics({"a": 1, "b": 1}, ["x", "a", "b"])
        self.assertEqual(result["recall@1"], 0)
        self.assertEqual(result["recall@3"], 1)
        self.assertEqual(result["precision@5"], 2 / 5)
        self.assertEqual(result["mrr@10"], .5)
        self.assertAlmostEqual(result["ndcg@10"], (1 / math.log2(3) + .5) / (1 + 1 / math.log2(3)))

    def test_duplicate_chunks_do_not_count_as_distinct_documents(self):
        self.assertEqual(unique_ids(["a", "a", "b", "a"]), ["a", "b"])
        result = metrics({"b": 1}, ["a", "a", "b"])
        self.assertEqual(result["mrr@10"], .5)
        self.assertEqual(result["precision@5"], .2)

    def test_empty_retrieval_is_a_failure_and_unanswerable_is_undefined(self):
        self.assertTrue(all(value == 0 for value in metrics({"a": 1}, []).values()))
        self.assertIsNone(metrics({}, ["a"]))

    def test_missing_label_is_not_positive_and_graded_ndcg(self):
        result = metrics({"a": 2, "b": 1, "c": 0}, ["c", "b", "a"])
        self.assertEqual(result["recall@1"], 0)
        self.assertAlmostEqual(result["ndcg@10"], (1 / math.log2(3) + 3 / 2) / (3 + 1 / math.log2(3)))

    def test_macro_denominator_keeps_failed_answerable_queries(self):
        rows = [{"m": metrics({"a": 1}, ["a"])}, {"m": metrics({"b": 1}, [])}, {"m": None}]
        self.assertEqual(aggregate(rows, "m")["recall@1"], .5)

    def test_nearest_rank_percentile(self):
        self.assertEqual(latency(list(range(1, 101)))["p95_ms"], 95)
        self.assertEqual(latency([12])["p95_ms"], 12)

    def test_ten_document_cutoff(self):
        ranking = [str(i) for i in range(11)]
        self.assertEqual(metrics({"9": 1}, ranking)["mrr@10"], .1)
        self.assertEqual(metrics({"10": 1}, ranking)["recall@10"], 0)

    def test_repository_path_rejected_before_loading_data_or_databases(self):
        with self.assertRaisesRegex(ValueError, "temporary directory"):
            run(SimpleNamespace(work_dir=Path.cwd()))

    def test_resource_counter_reads_own_process(self):
        self.assertGreater(resources()["peak_rss_bytes"], 0)

    def test_metadata_is_owner_scoped(self):
        records = CorpusRecords("alice", ["a", "b"])
        query = {"owner": "alice", "status": "indexed", "_id": {"$in": ["a", "foreign"]}}
        self.assertEqual(records.find(query, {}), [{"_id": "a"}])
        self.assertEqual(records.find({**query, "owner": "bob"}, {}), [])

    def test_cached_embeddings_delegate_to_chroma_and_online_uses_query_text(self):
        class Collection:
            def query(self, **kwargs):
                self.arguments = kwargs
                return {"actual_result": True}

        collection = Collection()
        capture = CaptureQuery(collection, {"question": [0.25, 0.75]})
        self.assertEqual(capture.query(query_texts=["question"], n_results=10), {"actual_result": True})
        self.assertEqual(collection.arguments, {"query_embeddings": [[0.25, 0.75]], "n_results": 10})
        capture.cache = None
        capture.query(query_texts=["question"], n_results=5)
        self.assertEqual(collection.arguments, {"query_texts": ["question"], "n_results": 5})

    def test_squad_sample_retains_official_ids_spans_and_full_corpus(self):
        payload = {"data": [{"title": "article", "paragraphs": [
            {"context": "Official answer context", "qas": [
                {"id": str(i), "question": f"Question {i}", "is_impossible": i % 2 == 1,
                 "answers": [] if i % 2 else [{"text": "answer", "answer_start": 9}]} for i in range(10)]},
            {"context": "Distractor paragraph", "qas": []}]}]}
        with patch.object(Path, "read_text", return_value=json.dumps(payload)):
            path = Path("squad.json")
            docs, questions, info = load_squad(path, 6, 42)
            self.assertEqual(load_squad(path, 6, 42)[1], questions)
        self.assertEqual(len(docs), 2)
        self.assertEqual(len(questions), 6)
        self.assertEqual(info["selected_answerable"], 3)
        for question in questions:
            if question["impossible"]:
                self.assertEqual(question["relevant"], {})
            else:
                self.assertEqual(question["relevant"], {"dev:0:0": 1})
                self.assertEqual(question["answers"], [{"text": "answer", "answer_start": 9}])

    def test_arguana_keeps_source_ids_labels_and_records_control_adaptation(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("arguana/corpus.jsonl", json.dumps({"_id": "official-doc", "title": "Topic", "text": "first\u0097second"}))
            archive.writestr("arguana/queries.jsonl", "\n".join(json.dumps(row) for row in [
                {"_id": "official-query", "text": "Original query"}, {"_id": "unreachable-query", "text": "Missing source query"}]))
            archive.writestr("arguana/qrels/test.tsv", "query-id\tcorpus-id\tscore\nofficial-query\tofficial-doc\t1\nunreachable-query\tabsent-doc\t1\n")
        buffer.seek(0)
        documents, questions, info = load_arguana(buffer)
        self.assertEqual(documents, [{"id": "official-doc", "text": "Topic\nfirst second"}])
        self.assertEqual(questions[0]["relevant"], {"official-doc": 1})
        self.assertEqual(info["txt_control_adaptations"], [{"id": "official-doc", "replaced_with_space": {"U+0097": 1}}])
        self.assertEqual(questions[1]["relevant"], {"absent-doc": 1})
        self.assertEqual(info["positives_absent_from_corpus"], [{"query_id": "unreachable-query", "missing_positive_ids": ["absent-doc"]}])


if __name__ == "__main__":
    unittest.main()
