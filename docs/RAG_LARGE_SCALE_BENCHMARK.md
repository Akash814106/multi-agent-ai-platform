# AgentFlow AI: large-scale retrieval baseline

Measured on 28 November 2026. Application baseline: `ec65e58`.

## Scope

This evaluation measures evidence retrieval, not generated answer quality. It uses
the real document chunker, Chroma ONNX all-MiniLM-L6-v2 embeddings, cosine HNSW
search, ownership filters, distance cutoff, and evidence-budget processing in
`backend/documents/store.py`. No retrieval algorithm, embedding model, chunking
setting, similarity threshold, application prompt, or frontend code was changed.

The benchmark imports neither the API/graph nor the production memory module.
Chroma lives below `%TEMP%\agentflow-rag-benchmark-20261128\run`, with dedicated
collections and a synthetic owner. Document metadata is a read-only in-memory
adapter; no MongoDB connection is made. Production fallback functions and socket
connections are blocked during evaluation. There are zero Groq/Exa calls, no
production data/telemetry access, no credential changes, and no commits or pushes.

## Unchanged retrieval configuration

| Setting | Baseline |
|---|---|
| Embeddings | Chroma `DefaultEmbeddingFunction`, ONNX all-MiniLM-L6-v2, 384 dimensions |
| Embedding input limit | Existing tokenizer truncates to 256 tokens and pads to 256 |
| Vector search | Chroma 1.5.9, cosine HNSW, existing default index/search parameters |
| Chunk size / overlap | 900 / 140 characters; existing whitespace normalization and boundary selection |
| Default candidate count | 5 chunks, before distance/budget processing |
| Maximum cosine distance | 0.70; smaller is more similar |
| Evidence budget | 4,500 characters total; up to 1,200 per excerpt |
| HTTP document selection limit | 5 documents; bypassed only by the internal benchmark to search the full corpus |
| Diagnostic candidate count | Explicit internal `top_k=10`; no change to the application's default/clamp |

The quality run batches and caches **real** MiniLM query embeddings, then calls
real Chroma through the existing `store.retrieve` processing. It does not mock
retrieval. A separate seeded sample uses uncached `query_texts` calls to measure
online latency and check agreement with cached rankings. Batching is an evaluation
execution choice, not an application optimization.

## Public datasets and adaptations

### BEIR ArguAna

Source: [official BEIR dataset list](https://github.com/beir-cellar/beir#beers-available-datasets)
and its [ArguAna archive](https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/arguana.zip).
The archive contains **8,674 documents, 1,406 test queries, and 1,406 positive
query/document relevance labels**. Every query has one official positive label.
All queries and documents are used; no sampling or training/tuning occurs.

Five official positive source IDs are absent from this exact corpus. All five
queries remain in the 1,406-query denominator and count as misses; no labels are
changed or inferred. The maximum source-coverage recall is therefore 1,401/1,406
(99.6444%) even before ranking errors:

| Official query ID | Absent official positive source ID |
|---|---|
| `test-education-ufsdfkhbwu-con03a` | `test-education-ufsdfkhbwu-con03b` |
| `test-free-speech-debate-yfsdfkhbwu-con03a` | `test-free-speech-debate-yfsdfkhbwu-con03b` |
| `test-politics-dhwem-pro06a` | `test-politics-dhwem-pro06b` |
| `test-science-sghwbdgmo-con03a` | `test-science-sghwbdgmo-con03b` |
| `test-society-asfhwapg-con04a` | `test-society-asfhwapg-con04b` |

ArguAna asks for a counterargument to an argument, rather than an answer span.
Official qrels determine relevance; this benchmark invents no expected prose
answers. Documents become TXT inputs containing `title + newline + text`, with
official IDs retained in the manifest and results. One control character,
`U+0097`, in `test-environment-aeghhgwpe-pro01a` is converted to a space solely for
TXT serialization because the existing validator rejects it. The downloaded
artifact remains unchanged, and this adaptation is recorded in the summary.

There are **48 repeated document texts** under distinct official IDs. The harness
assigns SHA256 IDs from owner plus official source ID, preserving all 8,674 official
documents rather than applying the upload endpoint's content-addressed deduplication.
This changes benchmark source identity only, not text embeddings or ranking logic.
Duplicate text with an unlabelled ID still counts as nonrelevant under official qrels.
The unchanged chunker produces **14,417 chunks**.

**1,298 query IDs also occur as corpus IDs.** Application scoring keeps those
self-matches, as the application does. A separate diagnostic excludes equal query
and source IDs, following [BEIR's evaluator convention](https://github.com/beir-cellar/beir/blob/main/beir/retrieval/evaluation.py).
It uses the same ten-chunk candidate pool without refilling it, so it is not a
standard, full top-ten-document BEIR leaderboard run. **513 queries exceed the
existing 256-token limit**, with a maximum of 1,087 tokens before truncation.

Archive SHA256: `cfdf79adce27a401b3cd3ea267903134dbfab2c6afeb95d7fe5724a00bf7557b`.
MD5 matches BEIR's published `8ad3e3c2a5867cdced806d6503f29b99`.

### SQuAD 2.0, separately adapted for document retrieval

Source: [Stanford's official SQuAD page](https://rajpurkar.github.io/SQuAD-explorer/)
and [development JSON](https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json).
The public dev split contains **11,873 questions: 5,928 answerable and 5,945
unanswerable**, across **35 articles and 1,204 paragraphs**.

The benchmark uses **3,000 selected questions: 1,498 answerable and 1,502
unanswerable**. It sorts official question IDs, samples each answerability stratum
with Python `random.Random(42)` in proportion to the full split, then sorts selected
IDs for evaluation. All 1,204 paragraphs remain in the corpus, including paragraphs
without selected questions; the question's original paragraph is not preselected.
Each paragraph is a separate TXT document, with stable `dev:article_index:paragraph_index`
IDs referring to the checksum-pinned official file. Titles are retained as metadata;
only original paragraph text is embedded. There are no duplicate paragraph texts.
The existing chunker produces **1,571 chunks**. No selected question exceeds 256 tokens.

For answerable queries, the official originating paragraph is the single positive
source. This is a deterministic adaptation of the official question/paragraph link,
**not human relevance judgments across the entire new corpus**. Other paragraphs
may contain a useful answer and remain unjudged. Official answer strings and character
offsets are retained unchanged. An additional evidence check requires an official
answer string to appear in a returned excerpt from the originating paragraph
(case-insensitive, whitespace-normalized); it is not answer EM/F1 or semantic entailment.

For unanswerable queries, the official label means unanswerable **in the original
paragraph**, not necessarily in the expanded corpus. Retrieval recall/MRR/nDCG have
no defined positive denominator for these questions and exclude them; nonempty
evidence is reported separately and does not by itself establish hallucination.
No answer-generation or official SQuAD EM/F1 score is claimed.

JSON SHA256: `80a5225e94905956a6446d296ca1093975c4d3b3260f1d6c8f68bc2ab77182d8`.

## Metric definitions

Chunks map back to official source documents. Repeated chunks of the same source
are deduplicated in first-occurrence rank order; there is no additional retrieval
to fill missing document slots. `K` is a cutoff in that available unique-document
ranking. Thus a five-chunk application result can have fewer than five documents,
and its Recall@10 cannot improve beyond its available results.

- Recall@K: retrieved positive source IDs in the first K unique documents / all
  official positive source IDs for that query, for K = 1, 3, 5, 10.
- Precision@5: positive source IDs in the first five unique documents / **5**, even
  when fewer than five documents survive. Both datasets have one labelled positive
  per answerable query, so the maximum is **0.20**, not 1.00.
- Hit Rate@5: fraction of labelled answerable queries with at least one positive
  in the first five unique documents. With one positive it equals Recall@5.
- MRR@10: reciprocal of the first positive rank within ten, or zero on a miss.
- nDCG@10: DCG using `(2^relevance - 1) / log2(rank + 1)`, divided by ideal DCG.
  All labels used here are binary. Metrics are macro averages over all labelled
  answerable queries. Query exceptions contribute zeros instead of disappearing.
- Latency: mean and nearest-rank p95; explicit warmup excluded. Cached full-run
  timings exclude embedding generation. Separately reported online timings include
  real per-question embedding, Chroma search, metadata checks and evidence trimming.
  They exclude HTTP/authentication, real MongoDB, generation, and network transport.
- Disk: logical file bytes in the isolated Chroma directory. Peak memory is the
  benchmark process's peak working set, not total machine memory or allocated VRAM.

## Measured results

Scores are fractions in [0, 1]. The datasets are reported separately; their
scores measure different tasks and are not directly comparable.

### ArguAna: 1,406 labelled queries

| Mode | R@1 | R@3 | R@5 | R@10 | P@5 | Hit@5 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Application default: five chunks | 0.0014 | 0.3926 | 0.5028 | 0.5028 | 0.1006 | 0.5028 | 0.2000 | 0.2763 |
| Ten chunks, same threshold/budget | 0.0014 | 0.3926 | 0.5526 | 0.5896 | 0.1105 | 0.5526 | 0.2165 | 0.3091 |
| Raw ten chunks, before threshold/budget | 0.0014 | 0.3926 | 0.5633 | 0.7119 | 0.1127 | 0.5633 | 0.2340 | 0.3497 |
| Raw ten-chunk pool, self IDs excluded | 0.2475 | 0.4915 | 0.6145 | 0.7119 | 0.1229 | 0.6145 | 0.3925 | 0.4697 |

Query execution failures: **0 / 1406**. Default results contain 4.154 unique sources on average; the raw ten-chunk pool contains 8.438.

| Default outcome, then ten-candidate diagnostic | Queries |
|---|---:|
| default hit | 707 |
| outside raw ten chunk pool | 405 |
| extended budget blocks recovery | 172 |
| found with ten candidates | 122 |

Miss categories are a conditional partition: first check the default result, then follow its misses through the ten-candidate diagnostic. Extended-budget/threshold blocks are not independent causal counts for the original five-candidate run. Five chunks of at most 900 characters fit the 4,500-character budget; raising the budget alone cannot recover evidence absent from those five candidates.

The first raw candidate is the query document itself for **1276 / 1,406** queries. Self-exclusion above is a diagnostic only; application behavior is unchanged. Of 699 default misses, 122 are recovered by ten candidates, 172 have relevant evidence in the raw ten-chunk pool but lose it to the extended-run budget, and 405 lack the official source in that pool. Those 405 include the five source-ID gaps listed above. No ArguAna gold source in the raw pool is lost solely to the distance cutoff.

### SQuAD: 1,498 labelled answerable queries

| Mode | R@1 | R@3 | R@5 | R@10 | P@5 | Hit@5 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Application default: five chunks | 0.6682 | 0.8418 | 0.8939 | 0.8939 | 0.1788 | 0.8939 | 0.7580 | 0.7922 |
| Ten chunks, same threshold/budget | 0.6682 | 0.8418 | 0.8992 | 0.9212 | 0.1798 | 0.8992 | 0.7624 | 0.8018 |
| Raw ten chunks, before threshold/budget | 0.6689 | 0.8445 | 0.9059 | 0.9473 | 0.1812 | 0.9059 | 0.7673 | 0.8113 |

Query execution failures: **0 / 3000**. Default results contain 4.441 unique sources on average; the raw ten-chunk pool contains 9.166.

| Default outcome, then ten-candidate diagnostic | Queries |
|---|---:|
| default hit | 1339 |
| outside raw ten chunk pool | 79 |
| extended threshold blocks recovery | 16 |
| extended budget blocks recovery | 23 |
| found with ten candidates | 41 |
| unanswerable in original paragraph | 1502 |

Miss categories are a conditional partition: first check the default result, then follow its misses through the ten-candidate diagnostic. Extended-budget/threshold blocks are not independent causal counts for the original five-candidate run. Five chunks of at most 900 characters fit the 4,500-character budget; raising the budget alone cannot recover evidence absent from those five candidates.

The extended result contains an official reference-answer string in its originating-paragraph excerpt for **90.5874%** of answerable questions. For **23** questions the source paragraph is retrieved but no official answer string survives in the excerpt. Document recall therefore overstates this narrower evidence-support check.

**1490 / 1,502** officially unanswerable-in-origin questions still receive nonempty default context. This is not an answer/hallucination score: the expanded corpus is not fully judged and no generator was called.

### Latency and resources

Latency samples are 100 questions per dataset, selected with seed 42 from its evaluated questions. Both default and extended calls are measured without embedding cache; cached rankings are checked against those calls. Indexing runs sequentially, one dataset at a time.

| Measurement | ArguAna | SQuAD |
|---|---:|---:|
| Official corpus documents | 8674 | 1204 |
| Indexed unique documents / chunks | 8674 / 14417 | 1204 / 1571 |
| Measured indexing time and scope | 948.45 s (resume verification and remaining indexing) | 382.03 s (cold indexing) |
| Retained / newly embedded chunks in completed indexing phase | 10144 / 4273 | 0 / 1571 |
| Index/query-embedding batch size | 32 | 16 |
| Real query embeddings: batch elapsed time | 295.72 s | 663.17 s |
| Default online retrieval: mean / p95 | 1238.25 / 3471.73 ms | 662.50 / 784.21 ms |
| Extended online retrieval: mean / p95 | 1055.05 / 3078.51 ms | 649.60 / 830.94 ms |
| Default cached-embedding retrieval: mean / p95, full quality run | 326.84 / 485.50 ms | 36.74 / 47.62 ms |
| Extended cached-embedding retrieval: mean / p95, full quality run | 321.25 / 463.04 ms | 37.32 / 48.25 ms |
| Cached / uncached ranking mismatches: default / extended | 0 / 0 | 0 / 0 |
| Peak process working set, whole completed process | 577.88 MiB | 442.09 MiB |
| Chroma logical disk bytes at end of queries | 111,718,088 (106.54 MiB) | 12,857,400 (12.26 MiB) |
| Chroma logical disk bytes after process exit | 111,718,088 | 12,857,400 |
| Question ID-list SHA256 | `354220cb3aa85edc770a16b95f2afb14380048a83ad4b0ae6e55f8d9c4637a1f` | `acc8d6717a72fada4c76fed3a65d0260bb448b8a675a8dd02ffc150391a47015` |

ArguAna resumed its interrupted index, verified its complete chunk ID set and embedded only missing chunks. Its table time is the measured resume/verification phase, not a cold 8,674-document build. The first attempt last logged 2,024.88 seconds at 6,000 documents; its exact stop time was not recorded, so no exact cumulative or cold indexing time is claimed. SQuAD quality evaluation reused its completed isolated index; its cold indexing time above comes from the original successful index build, not a cached rebuild. Query embedding caches were newly created for these measured runs. Dataset downloads and failed exploratory attempts are excluded from indexing time. Native model cache files occupy 91,332,068 bytes separately from each Chroma directory. These are laptop, warm-model, single-client timings, not production HTTP benchmarks or statistically repeated performance trials.


## Failed and weak examples

These are 24 actual weak/missed queries, selected reproducibly by failure category and stable ID order. Query excerpts are shortened only for readability. Expected sources come from official qrels or the official SQuAD paragraph link; descriptions are computed diagnostics, not new human judgments. Raw ranks refer to unique source IDs in the ten-chunk candidate pool.

### ArguAna examples

| Query ID / short excerpt | Official relevant source | Default first source | Relevant rank in raw pool | Observed weakness |
|---|---|---|---:|---|
| `test-culture-ascidfakhba-con03a` — The lack of control over, and profit from, art … | `test-culture-ascidfakhba-con03b` | `training-digital-freedoms-iphwclcp-con04a` | miss | outside raw ten chunk pool |
| `test-culture-ascidfakhba-con04a` — Artists often rely on copyright protection to financially support … | `test-culture-ascidfakhba-con04b` | `test-culture-ascidfakhba-con04a` | miss | outside raw ten chunk pool |
| `test-culture-ascidfakhba-pro01a` — Intellectual property is a legal fiction created for convenience … | `test-culture-ascidfakhba-pro01b` | `test-culture-ascidfakhba-pro01a` | miss | outside raw ten chunk pool |
| `test-culture-cgeeghwmeo-con04a` — The US has a long tradition of multiple languages … | `test-culture-cgeeghwmeo-con04b` | `test-culture-cgeeghwmeo-con04a` | 6 | extended budget blocks recovery |
| `test-culture-cgeeghwmeo-pro04a` — Bilingual education hurts students Bilingual education segregates students in … | `test-culture-cgeeghwmeo-pro04b` | `test-culture-cgeeghwmeo-pro04a` | 8 | extended budget blocks recovery |
| `test-culture-mmctghwbsa-pro03a` — Since advertising is pervasive in mediated messages, it has … | `test-culture-mmctghwbsa-pro03b` | `test-culture-mmctghwbsa-pro03a` | 10 | extended budget blocks recovery |
| `test-culture-mmctghwbsa-con02a` — Sexist advertising is subjective so would be too difficult … | `test-culture-mmctghwbsa-con02b` | `test-culture-mmctghwbsa-con02a` | 5 | found with ten candidates |
| `test-culture-thbcsbptwhht-pro03a` — Compensation is important to give the communities credit they … | `test-culture-thbcsbptwhht-pro03b` | `test-culture-thbcsbptwhht-pro03a` | 5 | found with ten candidates |
| `test-digital-freedoms-dfiphbgs-pro01a` — Open source software is more adaptable to government needs. … | `test-digital-freedoms-dfiphbgs-pro01b` | `test-digital-freedoms-dfiphbgs-pro01a` | 4 | found with ten candidates |
| `test-culture-ahrtsdlgra-con01a` — Social disgust can be central to artwork Some forms … | `test-culture-ahrtsdlgra-con01b` | `test-culture-ahrtsdlgra-con01a` | 2 | relevant source below rank 1 |
| `test-culture-ahrtsdlgra-con02a` — Freedom of speech Artists ought to be allowed to … | `test-culture-ahrtsdlgra-con02b` | `test-culture-ahrtsdlgra-con02a` | 3 | relevant source below rank 1 |
| `test-culture-ahrtsdlgra-con03a` — Restriction based on social disgust prevents socially liberal ideas … | `test-culture-ahrtsdlgra-con03b` | `test-culture-ahrtsdlgra-con03a` | 3 | relevant source below rank 1 |

### SQuAD examples

| Query ID / short excerpt | Official relevant source | Default first source | Relevant rank in raw pool | Observed weakness |
|---|---|---|---:|---|
| `56de10b44396321400ee2593` — What was the name of the Norman castle? … | `dev:0:9` | `dev:0:18` | miss | outside raw ten chunk pool |
| `56de15104396321400ee25b8` — Who was Robert's son? … | `dev:0:12` | `dev:0:20` | miss | outside raw ten chunk pool |
| `56e190bce3433e1400422fc8` — What kind of problems are one of the main … | `dev:1:6` | `dev:1:0` | miss | outside raw ten chunk pool |
| `56de17f9cffd8e1900b4b5e1` — Who was Margaret's husband? … | `dev:0:19` | `none` | 10 | extended threshold blocks recovery |
| `57096e1ced30961900e84105` — Who was given the highlights of most of the … | `dev:3:15` | `dev:4:0` | 2 | extended threshold blocks recovery |
| `571136b8a58dae1900cd6d24` — How is lap provided by overlapping the admission side … | `dev:6:5` | `none` | 8 | extended threshold blocks recovery |
| `56e1cbe2cd28a01900c67bae` — What measurement of time is used in polynomial time … | `dev:1:30` | `dev:1:11` | 10 | extended budget blocks recovery |
| `5705fc3a52bb89140068976e` — What is the high end of the temperature range … | `dev:2:16` | `dev:4:13` | 7 | extended budget blocks recovery |
| `57111ab8a58dae1900cd6c3c` — What protestant religions made Northern European counties safe for … | `dev:5:42` | `dev:5:33` | 10 | extended budget blocks recovery |
| `56e1dc62cd28a01900c67bcc` — What complexity class is commonly characterized by unknown algorithms … | `dev:1:33` | `dev:1:25` | 6 | found with ten candidates |
| `5705e3f252bb89140068966a` — Which coastline does Southern California touch? … | `dev:2:2` | `dev:2:9` | 8 | found with ten candidates |
| `5706074552bb8914006897d6` — Each of the extended metropolitan areas has a population … | `dev:2:22` | `dev:2:2` | 5 | found with ten candidates |

## Old eight-case evaluator: separate regression check

The existing `backend/evaluation/run.py` was rerun in isolation, using real local MiniLM retrieval and its existing deterministic answer fixtures. It uses six synthetic documents and eight small cases, with six answerable cases in the retrieval averages. No synthetic label is claimed to be independently human-verified.

| Existing evaluator metric | Measured result |
|---|---:|
| Passed cases | 8 / 8 |
| Recall@5 | 1.0000 |
| Precision@5, its original returned-passage denominator | 0.9167 |
| Hit Rate@5 | 1.0000 |

Its tiny, selected-document synthetic task, passage-level labels, variable precision denominator and fixture-generated answers differ from the public benchmarks. These scores are not directly comparable to either table above. The fixture citation/answer results are regression checks, not evidence of live LLM answer quality.


## Reproduction, limitations and optimization experiments

### Reproduce

Run from the repository root with the existing virtual environment. Keep datasets and Chroma outside the repository. HTTPS certificate verification should remain enabled; if a download is interrupted, verify its checksum before running the evaluator.

```powershell
$bench = Join-Path $env:TEMP 'agentflow-rag-benchmark-20261128'
New-Item -ItemType Directory -Force -Path $bench | Out-Null
$ProgressPreference = 'SilentlyContinue'
Invoke-WebRequest 'https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/arguana.zip' -OutFile (Join-Path $bench 'arguana.zip')
Invoke-WebRequest 'https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v2.0.json' -OutFile (Join-Path $bench 'dev-v2.0.json')
.\venv\Scripts\python.exe -m backend.evaluation.large_scale --dataset arguana --input "$bench/arguana.zip" --work-dir "$bench/run" --batch-size 32
.\venv\Scripts\python.exe -m backend.evaluation.large_scale --dataset squad --input "$bench/dev-v2.0.json" --work-dir "$bench/run" --questions 3000 --seed 42 --batch-size 16
.\venv\Scripts\python.exe -m unittest backend.evaluation.test_large_scale -v
```

The local MiniLM cache must already exist because evaluation blocks network connections. For a clean machine, populate the standard Chroma `DefaultEmbeddingFunction` cache separately before the offline run. Both input checksums are enforced by the harness. The dedicated job directory is derived from the dataset checksum and effective configuration. Complete indexes/query caches are reused and explicitly flagged; an interrupted index verifies preserved chunk IDs and embeds only missing chunks; its time is explicitly a resume measurement, not a cold-build measurement. Choose a new dedicated temporary work directory for another cold build; the harness does not delete existing stores.

Each job retains `index.json` (official-to-internal source IDs), `index-complete.json`, `query-embeddings-*.json`, `queries.jsonl` (every question, official labels/references, ranks, distances, excerpts, timings and errors), `online-latency.json`, and `summary.json`. The analyzer is read-only and imports no database/model:

```powershell
.\venv\Scripts\python.exe -m backend.evaluation.analyze_large_scale "$bench/run/<job>/summary.json"
```

The separate safe regression run can be reproduced with the production-storage
and network guards enabled:

```powershell
@'
import os, unittest
from contextlib import ExitStack
os.environ["ANONYMIZED_TELEMETRY"] = "False"
from backend.evaluation.large_scale import offline
with ExitStack() as stack:
    offline(stack)
    suite = unittest.defaultTestLoader.loadTestsFromNames([
        "backend.evaluation.test_large_scale", "backend.test_rag_evaluation"
    ])
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        raise SystemExit(1)
'@ | .\venv\Scripts\python.exe -
```

### Validation and incomplete coverage

- New evaluator regression suite: **13/13 passed**. Covers known metric values/cutoffs, fixed precision denominator, empty/error denominators, source deduplication, stable stratified sampling, official source/answer preservation, control-character adaptation, cache delegation, resource accounting and rejection of repository database paths.
- Existing evaluation regression suite: **3/3 passed**, including two repeat runs of the eight-case real-embedding evaluator; a separate saved eight-case run also passed.
- Git whitespace checks passed for tracked changes and each new file. Application retrieval/chunker file hashes match the starting baseline. No frontend code changed; frontend checks were not run.
- No unrestricted legacy test discovery, live provider tests, HTTP/auth/load tests, generation/citation correctness tests on these public datasets, or production database checks were run. No dataset scores are claimed for those paths.
- One initial SQuAD probe stopped at a Windows resource-counter bug in the new harness. That bug was fixed; the measured cold build used a fresh index. A partial uncached query run was superseded by the full batched/cached run, with separate uncached latency/agreement validation. ArguAna's primary download had interrupted transfers; the final archive passed its official MD5 and recorded SHA256.
- Full-corpus scope bypasses the existing five-document HTTP cap and uses a benchmark metadata adapter. Production uploads' transactions, deduplication, per-file deadlines, PDF extraction and MongoDB latency are not part of these indexing/latency figures. Bulk indexing calls the unchanged chunker and native Chroma embedding/upsert code, batching across source documents.
- HNSW is approximate and its build is not guaranteed bit-for-bit deterministic across fresh indexes, CPUs or package versions. Inputs, source IDs, sampling/order, settings and software/model hashes are pinned; cached-index reruns provide the closest repeatability. One laptop run and 100-query online samples do not establish performance confidence intervals. An exact full-corpus cold indexing time is unavailable for ArguAna because its original build was interrupted; the completed resume phase is measured explicitly. Evidence absent from the candidate pool combines representation, query truncation and ANN search effects; their causal contributions were not isolated with exact-vector search.
- Raw ten-chunk diagnostics are not a full top-ten unique-document retriever; duplicate source chunks consume candidates. Source-level success does not prove that an answer span survived trimming. Other useful sources may be unjudged. SQuAD impossible labels apply to the original paragraph. ArguAna counterargument scores do not substitute for document-QA quality.

### Prioritized experiments, not applied

Use a tuning partition separate from the final evaluation. Prefer SQuAD's official train split for QA tuning and keep the dev sample fixed. ArguAna offers only the test qrels used here; define and disclose a fixed development/holdout partition before tuning rather than repeatedly optimizing on the complete reported test score. Keep the unchanged baseline and evaluate one change at a time, with latency, evidence support, memory and disk tracked alongside recall.

1. **Candidate depth and source diversity.** Compare wider candidate pools with document-aware deduplication before evidence selection. In ArguAna, ten candidates recover 122 of 699 default misses. In SQuAD, requesting ten candidates already recovers 41 of 159 default misses, while repeated chunks reduce the ten-candidate pool to 9.166 unique sources on average. Expected trade-off: more local search/selection work and possibly less room for multiple useful chunks from one source; keep the same evidence budget initially to control Groq tokens.
2. **Evidence packing and answer-bearing chunk selection.** Test sentence-aware excerpts or small neighboring-chunk windows before increasing the token budget. In the ten-candidate diagnostic, the 4,500-character budget blocks recovery for 172 ArguAna and 23 SQuAD default misses, and 23 returned originating paragraphs lack an official answer string in their excerpts. These groups are different and can overlap. Expected trade-off: extra deterministic selection work; larger windows/budgets increase generation tokens and distractor exposure.
3. **Calibrate the distance cutoff on held-out data.** Sweep thresholds and inspect positive/negative score distributions instead of relaxing 0.70 globally. In the ten-candidate diagnostic, the cutoff blocks recovery for sixteen SQuAD default misses, but 1,490 of 1,502 impossible-in-origin questions already receive nonempty context. Expected trade-off: recall versus irrelevant context/abstention; distance alone is not an answerability guarantee. Validate generation abstention separately with a bounded future budget.
4. **Ranking improvements for evidence absent from the candidate pool.** First compare ANN against exact cosine over cached vectors to separate search loss from representation loss. Then compare inexpensive lexical+dense fusion or an appropriate small retrieval embedding model if needed. The raw ten-chunk pool lacks the official source for 405 ArguAna queries (including five unavailable source IDs) and 79 SQuAD answerable queries. Keep ArguAna as a distinct counterargument stress test rather than the sole model-selection target. Expected trade-off: another index or a full re-embedding job, extra RAM/disk/CPU, and tuning choices; no gain is assumed before measurement.
5. **Long-query handling as a separate ArguAna experiment.** Compare deterministic windowed/pooled query embeddings with the existing first-256-token representation. There are 513 over-limit ArguAna queries, but only one over-limit document chunk. Expected trade-off: several embeddings/searches per long query and more candidate merging; truncation is observed, but its causal contribution to misses is not established by this baseline.
6. **CPU latency work after quality choices are fixed.** Investigate embedding batching/caching and runtime thread settings under representative application concurrency. Keep cached-search latency separate from real online query latency; the measured MiniLM call dominates the SQuAD difference. Expected trade-off: cache memory, batching wait time, laptop contention and possible numerical differences; do not claim a production speedup from offline cache timings.

### Environment and artifact identities

Windows laptop, 4 logical CPUs, 6,390,202,368 bytes RAM (5.95 GiB). Python 3.13.7; Chroma 1.5.9; ONNX Runtime 1.26.0; NumPy 2.4.6; tokenizers 0.23.1; pypdf 7.1.0. No dependency was added.

- Model SHA256: `4f148ba8ae9c2c7fbee4af2b132db8d06c6a6545b47fc83bbb98c3d22b8393e6`.
- Tokenizer SHA256: `da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0`.
- Unchanged retrieval source SHA256: `decc4c22f737e933835b749fe326251ffecbc2ebea86a058097f071e459d40a8`.
- Unchanged extraction/chunking source SHA256: `0f00d656ec02d8595ddac2b8987b4f166dd12543cccecfcc8d6c14a5c5cfd236`.

Machine-readable summaries and representative-example diagnostics are retained beside this report under `docs/benchmarks/`. Large downloaded corpora, cached vectors, complete per-query logs and disposable Chroma files remain under the OS temporary directory, not in Git. This directory may eventually be cleaned by Windows; rerun the commands to reconstruct it. No cleanup of existing production or benchmark data was performed.
