"""Offline public-data retrieval benchmark; never imports the API or memory store.

Download official inputs separately, then run this module. All Chroma files must
live below the OS temporary directory. No application settings are changed.
"""

import argparse
from collections import Counter
from contextlib import ExitStack
import csv
import ctypes
from datetime import UTC, datetime
import hashlib
import io
import json
import math
import os
from pathlib import Path
import platform
import random
import socket
import statistics
import tempfile
from time import perf_counter
import unicodedata
from unittest.mock import patch
import zipfile


SEED = 42
URLS = {
    "arguana": "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/arguana.zip",
    "squad": "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json",
}
SHA256 = {
    # Filled from the downloaded, official artifacts and checked before indexing.
    "squad": "80a5225e94905956a6446d296ca1093975c4d3b3260f1d6c8f68bc2ab77182d8",
    "arguana": "cfdf79adce27a401b3cd3ea267903134dbfab2c6afeb95d7fe5724a00bf7557b",
}


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def load_arguana(path):
    with zipfile.ZipFile(path) as archive:
        def lines(name):
            return [json.loads(line) for line in archive.read("arguana/" + name).decode().splitlines()]

        corpus = lines("corpus.jsonl")
        queries = {row["_id"]: row["text"] for row in lines("queries.jsonl")}
        labels = {}
        for row in csv.DictReader(io.StringIO(archive.read("arguana/qrels/test.tsv").decode()), delimiter="\t"):
            if int(row["score"]) > 0:
                labels.setdefault(row["query-id"], {})[row["corpus-id"]] = int(row["score"])
    documents, adaptations = [], []
    for row in corpus:
        text = (row.get("title", "") + "\n" + row["text"]).strip()
        controls = Counter(c for c in text if unicodedata.category(c) == "Cc" and c not in "\t\r\n")
        if controls:
            # Public-data format adaptation only: the upload validator rejects C1
            # controls. Keep official files/IDs/qrels intact and record every edit.
            adaptations.append({"id": row["_id"], "replaced_with_space": {f"U+{ord(c):04X}": n for c, n in controls.items()}})
            text = "".join(" " if c in controls else c for c in text)
        documents.append({"id": row["_id"], "text": text})
    questions = [{"id": qid, "text": queries[qid], "relevant": labels[qid], "answers": []}
                 for qid in sorted(labels)]
    corpus_ids = {document["id"] for document in documents}
    missing = [{"query_id": question["id"], "missing_positive_ids": sorted(set(question["relevant"]) - corpus_ids)}
               for question in questions if set(question["relevant"]) - corpus_ids]
    return documents, questions, {"split": "test", "available_queries": len(queries), "qrels": sum(map(len, labels.values())),
                                  "txt_control_adaptations": adaptations, "positives_absent_from_corpus": missing}


def load_squad(path, count=3000, seed=SEED):
    payload = json.loads(path.read_text(encoding="utf-8"))
    documents, answerable, impossible = [], [], []
    for article_index, article in enumerate(payload["data"]):
        for paragraph_index, paragraph in enumerate(article["paragraphs"]):
            # IDs refer to the immutable official file's article/paragraph offsets.
            docid = f"dev:{article_index}:{paragraph_index}"
            documents.append({"id": docid, "text": paragraph["context"], "title": article["title"]})
            for qa in paragraph["qas"]:
                negative = qa["is_impossible"]
                row = {"id": qa["id"], "text": qa["question"], "relevant": {} if negative else {docid: 1},
                       "answers": qa["answers"], "origin": docid, "impossible": negative}
                (impossible if negative else answerable).append(row)
    if not 2 <= count <= len(answerable) + len(impossible):
        raise ValueError("Sample size must be between 2 and the available query count")
    rng = random.Random(seed)
    positive_count = round(count * len(answerable) / (len(answerable) + len(impossible)))
    selected = rng.sample(sorted(answerable, key=lambda q: q["id"]), positive_count)
    selected += rng.sample(sorted(impossible, key=lambda q: q["id"]), count - positive_count)
    return documents, sorted(selected, key=lambda q: q["id"]), {
        "split": "dev-v2.0", "seed": seed, "available_queries": len(answerable) + len(impossible),
        "available_answerable": len(answerable), "available_unanswerable": len(impossible),
        "articles": len(payload["data"]), "selected_answerable": positive_count,
        "selected_unanswerable": count - positive_count,
    }


def unique_ids(ids):
    return list(dict.fromkeys(ids))


def metrics(relevant, ranking):
    """Document-level, macro averaged later; precision has a fixed denominator."""
    ranking = unique_ids(ranking)
    positive = {key: value for key, value in relevant.items() if value > 0}
    if not positive:
        return None
    scores = {f"recall@{k}": len(set(ranking[:k]) & positive.keys()) / len(positive) for k in (1, 3, 5, 10)}
    scores["precision@5"] = len(set(ranking[:5]) & positive.keys()) / 5
    scores["hit@5"] = int(bool(set(ranking[:5]) & positive.keys()))
    scores["mrr@10"] = next((1 / (i + 1) for i, key in enumerate(ranking[:10]) if key in positive), 0)
    gains = lambda values: sum((2 ** value - 1) / math.log2(i + 2) for i, value in enumerate(values))
    scores["ndcg@10"] = gains([positive.get(key, 0) for key in ranking[:10]]) / gains(sorted(positive.values(), reverse=True)[:10])
    return scores


def aggregate(rows, field):
    values = [row[field] for row in rows if row[field] is not None]
    return {key: statistics.fmean(row[key] for row in values) for key in values[0]} if values else {}


def latency(values):
    ordered = sorted(values)
    return {"mean_ms": statistics.fmean(values), "p95_ms": ordered[math.ceil(.95 * len(ordered)) - 1],
            "count": len(values), "p95_method": "nearest rank"} if values else {}


def resources():
    if os.name == "nt":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]

        class Memory(ctypes.Structure):
            _fields_ = [("length", wintypes.DWORD), ("load", wintypes.DWORD)] + [
                (name, ctypes.c_ulonglong) for name in ("total", "available", "page", "availpage", "virtual", "availvirtual", "extended")]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
        if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        memory = Memory()
        memory.length = ctypes.sizeof(memory)
        kernel.GlobalMemoryStatusEx(ctypes.byref(memory))
        return {"rss_bytes": counters.WorkingSetSize, "peak_rss_bytes": counters.PeakWorkingSetSize,
                "system_available_bytes": memory.available, "system_total_bytes": memory.total}
    import resource
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (1 if platform.system() == "Darwin" else 1024)
    return {"peak_rss_bytes": peak}


def disk_bytes(path):
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


class CorpusRecords:
    """Read-only benchmark metadata, replacing MongoDB, never vector retrieval."""
    def __init__(self, owner, ids):
        self.owner, self.ids = owner, set(ids)

    def find(self, query, projection):
        if query["owner"] != self.owner or query["status"] != "indexed":
            return []
        return [{"_id": key} for key in query["_id"]["$in"] if key in self.ids]


class CaptureQuery:
    """Real Chroma, optionally using cached real MiniLM query embeddings."""
    def __init__(self, collection, cache=None):
        self.collection = collection
        self.cache = cache

    def query(self, **kwargs):
        start = perf_counter()
        if self.cache is not None:
            kwargs["query_embeddings"] = [self.cache[text] for text in kwargs.pop("query_texts")]
        self.last = self.collection.query(**kwargs)
        self.milliseconds = (perf_counter() - start) * 1000
        return self.last


def offline(stack):
    def forbidden(*args, **kwargs):
        raise RuntimeError("Network/production access is forbidden in the retrieval benchmark")

    stack.enter_context(patch.object(socket.socket, "connect", forbidden))
    stack.enter_context(patch.object(socket.socket, "connect_ex", forbidden))
    from backend.documents import store
    stack.enter_context(patch.object(store, "vectors", forbidden))
    stack.enter_context(patch.object(store, "document_records", forbidden))


def run(args):
    # Refuse production/repository paths, even when explicitly supplied.
    root = args.work_dir.resolve()
    temp_root = Path(tempfile.gettempdir()).resolve()
    if not root.is_relative_to(temp_root) or root == temp_root:
        raise ValueError("--work-dir must be a dedicated child of the OS temporary directory")
    root.mkdir(parents=True, exist_ok=True)
    checksum = digest(args.input)
    if args.dataset in SHA256 and checksum != SHA256[args.dataset]:
        raise ValueError("Input checksum differs from the measured official artifact")
    documents, questions, dataset_info = (load_arguana(args.input) if args.dataset == "arguana"
                                         else load_squad(args.input, args.questions, args.seed))
    import chromadb
    from chromadb.config import Settings
    from backend.documents import store
    from backend.documents.extraction import chunks_from, setting

    config = {"embedding": "all-MiniLM-L6-v2 / Chroma DefaultEmbeddingFunction / ONNX",
              "distance": "cosine", "chunk_chars": setting("DOCUMENT_CHUNK_CHARS", 900, 200, 1200),
              "chunk_overlap": setting("DOCUMENT_CHUNK_OVERLAP", 140, 0, setting("DOCUMENT_CHUNK_CHARS", 900, 200, 1200) // 3),
              "threshold": store.max_cosine_distance(), "context_chars": setting("DOCUMENT_CONTEXT_CHARS", 4500, 300, 8000),
              "default_top_k": setting("DOCUMENT_TOP_K", 5, 1, 8), "diagnostic_top_k": 10,
              "chroma_version": chromadb.__version__, "batch_size": args.batch_size}
    if args.dataset == "arguana":
        config["source_identity"] = "SHA256(owner + NUL + official source ID); retain duplicate texts as separate official documents"
    fingerprint = hashlib.sha256(json.dumps({"dataset": checksum, "config": config, "harness": 2}, sort_keys=True).encode()).hexdigest()[:16]
    job = root / (args.dataset + "-" + fingerprint)
    if not job.resolve().is_relative_to(root):
        raise ValueError("Benchmark job path escapes its temporary root")
    job.mkdir(exist_ok=True)
    owner = "public-benchmark-" + fingerprint
    chroma_path = job / "chroma"
    if not chroma_path.resolve().is_relative_to(job.resolve()):
        raise ValueError("Chroma path escapes its benchmark job")
    client = chromadb.PersistentClient(path=str(chroma_path), settings=Settings(anonymized_telemetry=False))
    collection = store.document_collection(client, "benchmark_" + fingerprint)
    manifest_path = job / "index.json"
    completed_path = job / "index-complete.json"
    manifest = []
    for document in documents:
        data = document["text"].encode("utf-8")
        docid = (hashlib.sha256((owner + "\0" + document["id"]).encode()).hexdigest() if args.dataset == "arguana"
                 else store.document_id_for(owner, data, "benchmark.txt"))
        manifest.append({"id": document["id"], "document_id": docid})
    parents = {}
    for row in manifest:
        parents.setdefault(row["document_id"], []).append(row["id"])
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if not completed_path.exists():
        started = perf_counter()
        existing_ids = set(collection.get(include=[])["ids"])
        expected_ids = set()
        batch = []
        chunks = 0
        retained = 0
        newly_embedded = 0
        seen = set()

        def flush():
            collection.upsert(ids=[row[0] for row in batch], documents=[row[1] for row in batch],
                              metadatas=[row[2] for row in batch])
            batch.clear()

        for number, (document, row) in enumerate(zip(documents, manifest), 1):
            if row["document_id"] in seen:
                continue
            seen.add(row["document_id"])
            for index, (page, text) in enumerate(chunks_from(document["text"].encode("utf-8"), "benchmark.txt")):
                chunkid = f"{row['document_id']}:{index}"
                expected_ids.add(chunkid)
                chunks += 1
                if chunkid in existing_ids:
                    retained += 1
                    continue
                batch.append((chunkid, text, {"owner": owner, "document_id": row["document_id"],
                              "filename": document["id"] + ".txt", "chunk_id": chunkid, "chunk_index": index + 1}))
                newly_embedded += 1
                if len(batch) >= args.batch_size:
                    flush()
            if number % 250 == 0:
                usage = resources()
                print(json.dumps({"phase": "index", "documents": number, "chunks": chunks,
                                  "seconds": round(perf_counter() - started, 2), **usage}), flush=True)
                if usage.get("system_available_bytes", 2**30) < 256 * 2**20:
                    raise RuntimeError("Less than 256 MiB RAM available; index is resumable by upsert")
        if batch:
            flush()
        if set(collection.get(include=[])["ids"]) != expected_ids:
            raise RuntimeError("Indexed chunk IDs do not match the complete official corpus")
        indexing = {"seconds": perf_counter() - started, "documents": len(documents), "unique_documents": len(parents),
                    "chunks": collection.count(), "resources": resources(), "disk_bytes": disk_bytes(chroma_path),
                    "timing_scope": "resume verification and remaining indexing" if existing_ids else "cold indexing",
                    "preexisting_chunks": len(existing_ids), "retained_chunks": retained,
                    "newly_embedded_chunks": newly_embedded, "complete_chunk_ids_verified": True}
        completed_path.write_text(json.dumps(indexing, indent=2), encoding="utf-8")
        reused = False
    else:
        indexing = json.loads(completed_path.read_text(encoding="utf-8"))
        if collection.count() != indexing["chunks"]:
            raise RuntimeError("Cached index is incomplete")
        reused = True
    print(json.dumps({"phase": "indexed", "cached": reused, **indexing}), flush=True)
    records = CorpusRecords(owner, parents)
    document_ids = list(parents)
    selected_digest = hashlib.sha256("\n".join(q["id"] for q in questions).encode()).hexdigest()
    cache_path = job / ("query-embeddings-" + selected_digest[:16] + ".json")
    cache_reused = cache_path.exists()
    started = perf_counter()
    if cache_reused:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    else:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
        embed = DefaultEmbeddingFunction()
        cache = {}
        for offset in range(0, len(questions), args.batch_size):
            texts = [question["text"] for question in questions[offset:offset + args.batch_size]]
            for text, vector in zip(texts, embed(texts)):
                cache[text] = vector.tolist()
            if offset % (args.batch_size * 10) == 0:
                print(json.dumps({"phase": "query_embeddings", "completed": min(offset + args.batch_size, len(questions)),
                                  "total": len(questions), "seconds": round(perf_counter() - started, 2)}), flush=True)
        temporary = cache_path.with_suffix(".partial")
        temporary.write_text(json.dumps(cache), encoding="utf-8")
        temporary.replace(cache_path)
    query_embedding_seconds = perf_counter() - started
    capture = CaptureQuery(collection, cache)
    # Explicit warmup, excluded from per-query steady-state timings.
    start = perf_counter()
    # Use a selected real query already present in the embedding cache.
    store.retrieve(owner, document_ids, questions[0]["text"], collection=capture, records=records)
    warmup = perf_counter() - start
    rows = []
    output = job / "queries.jsonl"
    with output.open("w", encoding="utf-8") as handle:
        for number, question in enumerate(questions, 1):
            result = {"id": question["id"], "question": question["text"], "relevant": question["relevant"],
                      "answers": question["answers"], "impossible": question.get("impossible", False)}
            try:
                for name, top_k in (("default", None), ("extended", 10)):
                    start = perf_counter()
                    sources = store.retrieve(owner, document_ids, question["text"], top_k=top_k,
                                             collection=capture, records=records)
                    result[name + "_ms"] = (perf_counter() - start) * 1000
                    result[name + "_chroma_ms"] = capture.milliseconds
                    ranking = unique_ids(key for source in sources for key in parents[source["document_id"]])
                    result[name + "_ranking"] = ranking
                    result[name + "_metrics"] = metrics(question["relevant"], ranking)
                    result[name + "_chunks"] = len(sources)
                    if name == "extended":
                        raw = capture.last
                        candidates = [{"ids": parents[entry["document_id"]], "chunk_id": entry["chunk_id"],
                                       "distance": distance, "excerpt": passage}
                                      for entry, distance, passage in zip(raw["metadatas"][0], raw["distances"][0], raw["documents"][0])]
                        raw_ids = unique_ids(key for candidate in candidates for key in candidate["ids"])
                        result["raw_candidates"] = candidates
                        result["raw_metrics"] = metrics(question["relevant"], raw_ids)
                        result["raw_without_self_metrics"] = metrics(question["relevant"], [key for key in raw_ids if key != question["id"]])
                        result["context_chars"] = sum(len(source["excerpt"]) for source in sources)
                        answers = [" ".join(answer["text"].split()).casefold() for answer in question["answers"]]
                        result["answer_span_in_origin_excerpt"] = any(
                            set(parents[source["document_id"]]) & question["relevant"].keys()
                            and any(answer in source["excerpt"].casefold() for answer in answers) for source in sources) if answers else None
                result["error"] = None
            except Exception as error:
                # Keep failures in aggregate denominators as zero, never silently drop.
                result["error"] = f"{type(error).__name__}: {error}"
                result["answer_span_in_origin_excerpt"] = False if question["answers"] else None
                for name in ("default", "extended", "raw", "raw_without_self"):
                    result[name + "_metrics"] = metrics(question["relevant"], [])
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
            handle.flush()
            rows.append(result)
            if number % 100 == 0:
                print(json.dumps({"phase": "query", "completed": number, "total": len(questions), **resources()}), flush=True)
    # Quality uses batched real embeddings. Separately measure real online
    # query-text embedding + Chroma + metadata/context processing, without cache.
    online = []
    capture.cache = None
    by_id = {row["id"]: row for row in rows}
    sample = sorted(random.Random(args.seed).sample(questions, min(args.latency_queries, len(questions))), key=lambda q: q["id"])
    for number, question in enumerate(sample, 1):
        item = {"id": question["id"]}
        for name, top_k in (("default", None), ("extended", 10)):
            start = perf_counter()
            sources = store.retrieve(owner, document_ids, question["text"], top_k=top_k, collection=capture, records=records)
            item[name + "_ms"] = (perf_counter() - start) * 1000
            item[name + "_chroma_ms"] = capture.milliseconds
            ranking = unique_ids(key for source in sources for key in parents[source["document_id"]])
            item[name + "_same_ranking"] = ranking == by_id[question["id"]].get(name + "_ranking")
        online.append(item)
        if number % 25 == 0:
            print(json.dumps({"phase": "online_latency", "completed": number, "total": len(sample)}), flush=True)
    (job / "online-latency.json").write_text(json.dumps(online, indent=2), encoding="utf-8")
    summary = {"dataset": args.dataset, "source": URLS[args.dataset], "input_sha256": checksum,
               "evaluated_at": datetime.now(UTC).isoformat(), "python": platform.python_version(),
               "config": config, "dataset_info": dataset_info, "queries": len(questions),
               "selected_ids_sha256": selected_digest,
               "index": indexing, "index_reused": reused, "warmup_seconds": warmup,
               "query_embeddings": {"reused": cache_reused, "seconds": query_embedding_seconds, "count": len(questions), "batch_size": args.batch_size},
               "metrics": {name: aggregate(rows, name + "_metrics") for name in ("default", "extended", "raw", "raw_without_self")},
               "latency": {name: latency([row[name] for row in rows if name in row]) for name in (
                   "default_ms", "extended_ms", "default_chroma_ms", "extended_chroma_ms")},
               "online_latency": {name: latency([row[name] for row in online]) for name in (
                   "default_ms", "extended_ms", "default_chroma_ms", "extended_chroma_ms")},
               "cached_vs_online_ranking_mismatches": {name: sum(not row[name + "_same_ranking"] for row in online) for name in ("default", "extended")},
               "failed_queries": sum(bool(row["error"]) for row in rows),
               "default_returned_chunks": dict(Counter(row.get("default_chunks", 0) for row in rows)),
               "extended_returned_chunks": dict(Counter(row.get("extended_chunks", 0) for row in rows)),
               "origin_answer_span_hit_rate": statistics.fmean(row["answer_span_in_origin_excerpt"] for row in rows
                   if row.get("answer_span_in_origin_excerpt") is not None) if args.dataset == "squad" else None,
               "unanswerable_nonempty_context": sum(row.get("default_chunks", 0) > 0 for row in rows if row["impossible"]),
               "resources_after_queries": resources(), "chroma_disk_bytes_after_queries": disk_bytes(chroma_path),
               "query_results": str(output), "job_path": str(job)}
    (job / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2), flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=URLS, required=True)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--questions", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--batch-size", type=int, choices=range(1, 33), default=16)
    parser.add_argument("--latency-queries", type=int, default=100)
    args = parser.parse_args()
    if args.latency_queries < 1:
        parser.error("--latency-queries must be positive")
    with ExitStack() as stack:
        offline(stack)
        run(args)


if __name__ == "__main__":
    main()
