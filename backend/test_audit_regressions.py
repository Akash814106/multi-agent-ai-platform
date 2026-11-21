"""Offline audit probes. Expected failures record unfixed production defects.

Run explicitly with unittest; never discover legacy provider demo scripts.
All database imports are isolated before application initialization.
"""
import json
import os
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import chromadb
import mongomock
from fastapi.testclient import TestClient
from jose import jwt


with (
    patch.dict(os.environ, {
        "MONGO_URI": "mongodb://localhost:27017", "JWT_SECRET_KEY": "audit-test-only",
        "JWT_ALGORITHM": "HS256", "GROQ_API_KEY": "audit-placeholder", "EXA_API_KEY": "audit-placeholder",
    }),
    patch("pymongo.MongoClient", mongomock.MongoClient),
    patch("chromadb.PersistentClient", side_effect=lambda *a, **k: chromadb.EphemeralClient()),
):
    from backend.api import main
    from backend.auth import jwt_handler
    from backend.graph import nodes
    from backend.utils.chat_events import ChatEvents, chat_events
    from backend.workflows import task_processor


class AuditRegressionTests(unittest.TestCase):
    def setUp(self):
        from backend.auth.accounts import ensure_email_index
        # Independent mongomock clients can compare equal by namespace despite
        # having separate stores. Never reuse index preparation across fixtures.
        ensure_email_index.cache_clear()
        self.users = mongomock.MongoClient().audit.users
        self.enterContext(patch.object(main, "users_collection", self.users))
        self.enterContext(patch("backend.utils.request_trace.schedule_metrics"))
        self.client = self.enterContext(TestClient(main.app, raise_server_exceptions=False))

    def register(self, **overrides):
        body = {"username": "Audit", "email": "audit@example.invalid", "password": "audit-disposable"}
        body.update(overrides)
        return self.client.post("/register", json=body)

    def headers(self, **claims):
        return {"Authorization": "Bearer " + jwt_handler.create_access_token({
            "sub": "audit@example.invalid", "user_id": "audit", **claims,
        })}

    def test_auth_duplicate_and_nonexistent_login(self):
        self.assertEqual(self.register().status_code, 200)
        self.assertEqual(self.register().status_code, 400)
        result = self.client.post("/login", json={"email": "absent@example.invalid", "password": "disposable"})
        self.assertEqual(result.status_code, 401)
        self.assertEqual(result.json()["detail"], "Invalid email or password")

    def test_registration_rejects_invalid_email(self):
        self.assertEqual(self.register(email="not-an-email").status_code, 422)

    def test_registration_rejects_empty_fields(self):
        self.assertEqual(self.register(username="", email="", password="").status_code, 422)

    def test_password_suffix_after_bcrypt_limit_is_not_accepted(self):
        # Neither disposable password is printed or saved outside the mock DB.
        self.assertEqual(self.register(password="a" * 72 + "first").status_code, 200)
        result = self.client.post("/login", json={
            "email": "audit@example.invalid", "password": "a" * 72 + "different",
        })
        self.assertEqual(result.status_code, 401)

    def test_concurrent_registration_has_one_winner(self):
        barrier = threading.Barrier(2)
        storage_lock = threading.Lock()
        from backend.auth.accounts import ensure_email_index
        ensure_email_index(self.users)
        original = self.users.insert_one

        def race(*args, **kwargs):
            barrier.wait(timeout=5)
            # mongomock's constraint check + insert is not atomic. Model one
            # atomic MongoDB write, while both HTTP requests still pass lookup.
            with storage_lock:
                return original(*args, **kwargs)

        with patch.object(self.users, "insert_one", side_effect=race):
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(pool.map(lambda _: self.register(), range(2)))
        self.assertEqual(sum(response.status_code == 200 for response in responses), 1)
        self.assertEqual(sorted(response.status_code for response in responses), [200, 400])
        self.assertEqual(self.users.count_documents({}), 1)

    def test_expired_modified_and_missing_tokens_deny_all_protected_surfaces(self):
        expired = jwt.encode({"sub": "audit@example.invalid", "user_id": "audit",
                              "exp": datetime.now(UTC) - timedelta(seconds=60)},
                             jwt_handler.SECRET_KEY, algorithm=jwt_handler.ALGORITHM)
        modified = jwt.encode({"sub": "audit@example.invalid", "user_id": "audit",
                               "exp": datetime.now(UTC) + timedelta(hours=1)},
                              "wrong-audit-signing-key", algorithm=jwt_handler.ALGORITHM)
        for headers in ({}, {"Authorization": "Bearer " + expired}, {"Authorization": "Bearer " + modified}):
            for path in ("/chat", "/chat/stream"):
                with self.subTest(path=path):
                    self.assertEqual(self.client.post(path, headers=headers, json={"query": "Hi"}).status_code, 401)
            for path in ("/documents", "/observability/summary", "/observability/requests", "/observability/benchmark"):
                with self.subTest(path=path):
                    self.assertEqual(self.client.get(path, headers=headers).status_code, 401)

    def test_missing_required_auth_fields(self):
        for path in ("/register", "/login"):
            self.assertEqual(self.client.post(path, json={}).status_code, 422)

    def test_direct_path_does_not_inject_unrelated_memory(self):
        captured = []
        with (patch.object(nodes, "retrieve_memory", return_value=[["Obsolete preference unrelated to arithmetic"]]),
              patch.object(nodes, "direct_response_agent", side_effect=lambda query: captured.append(query) or "4")):
            nodes.direct_response_node({"current_user": "audit@example.invalid", "user_query": "What is 2+2?"})
        self.assertEqual(captured, ["What is 2+2?"])

    def test_complex_memory_skip_keeps_original_query(self):
        with (patch.object(nodes, "retrieve_memory", return_value=[["unrelated preference"]]),
              patch.object(nodes, "memory_router_agent", return_value="SKIP_MEMORY")):
            result = nodes.memory_node({"current_user": "audit@example.invalid", "enhanced_user_query": "Plan study"})
        self.assertEqual(result["enhanced_query"], "Plan study")

    def test_planner_task_limit_and_empty_plan(self):
        with patch.object(nodes, "planner_agent", return_value="Goal: Audit\n" + "\n".join(f"{i}. task {i}" for i in range(1, 9))):
            result = nodes.planner_node({"enhanced_user_query": "Audit"})
        self.assertEqual(len(result["tasks"]), 4)
        self.assertIn("task 8", result["tasks"][-1])
        with patch.object(nodes, "planner_agent", return_value="No numbered tasks"):
            with self.assertRaises(Exception) as caught:
                nodes.planner_node({"enhanced_user_query": "Audit"})
        self.assertEqual(caught.exception.category, "invalid_response")

    def test_parallel_workers_respect_limit(self):
        active = 0
        maximum = 0
        lock = threading.Lock()

        def task(*args, **kwargs):
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(maximum, active)
            time.sleep(0.03)
            with lock:
                active -= 1
            return {"revision_executed": 0, "revision_skipped": 1, "status": "SUCCESS"}

        with (patch.dict(os.environ, {"RESEARCH_MAX_WORKERS": "2"}),
              patch.object(nodes, "process_task", side_effect=task), patch.object(nodes, "queue_research")):
            result = nodes.parallel_task_node({"goal": "test", "tasks": ["a", "b", "c", "d"]})
        self.assertEqual(maximum, 2)
        self.assertEqual(result["metrics"]["task_count"], 4)

    def test_revision_maximum_and_no_improvement_stop(self):
        for scores, expected_revisions in (([2, 4, 6], 2), ([5, 5], 1), ([9], 0)):
            with (patch.object(task_processor, "research_agent", return_value=("findings", "sources", None)),
                  patch.object(task_processor, "critic_agent", side_effect=[{"score": score} for score in scores]),
                  patch.object(task_processor, "revision_agent", return_value="revised") as revision):
                result = task_processor.process_task("goal", "task")
            self.assertEqual(revision.call_count, expected_revisions)
            self.assertEqual(result["revision_executed"], expected_revisions)

    def test_citation_validity_does_not_establish_factual_support(self):
        from backend.documents.answers import answer_documents
        source = {"id": 1, "excerpt": "The window is seventeen days."}
        result = answer_documents("How long?", "audit", ["doc"], lookup=lambda *a: [source],
                                  generate=lambda *a, **k: "The window is ninety-nine days [1].")
        self.assertEqual(result["final_summary"], "The window is ninety-nine days [1].")
        self.assertEqual(result["sources"], [source])

    def test_document_json_and_source_markers(self):
        from backend.documents.answers import answer_documents
        source = {"id": 1, "excerpt": "The window is seventeen days."}
        result = answer_documents("Return JSON only", "audit", ["doc"], lookup=lambda *a: [source],
                                  generate=lambda *a, **k: '{"days":17,"citations":[1,9]}')
        value = json.loads(result["final_summary"].removeprefix("```json\n").removesuffix("\n```"))
        self.assertEqual(value, {"days": 17, "citations": [1]})
        result = answer_documents("How long?", "audit", ["doc"], lookup=lambda *a: [source],
                                  generate=lambda *a, **k: "Seventeen days [Source 1].")
        self.assertEqual(result["final_summary"], "Seventeen days [1].")

    def test_provider_count_includes_retry_dispatches(self):
        from backend.utils.groq_client import GroqClient
        from backend.utils.chat_events import invoke_model
        from backend.utils.telemetry import active_metrics, start_metrics
        import groq
        import httpx
        client = GroqClient(None)
        client.__dict__["model"] = Mock()
        response = httpx.Response(429, request=httpx.Request("POST", "https://example.invalid"))
        client.model.invoke.side_effect = [
            groq.RateLimitError("synthetic rate limit", response=response, body=None),
            SimpleNamespace(content="ok"),
        ]
        metrics = start_metrics("audit")
        token = active_metrics.set(metrics)
        try:
            with patch("backend.utils.chat_events.retry_delay", return_value=0):
                self.assertEqual(invoke_model(client, "synthetic").content, "ok")
            self.assertEqual(metrics.llm_calls, 2)
        finally:
            active_metrics.reset(token)

    def test_real_graph_dispatch_counts_with_mocked_model_and_search(self):
        from backend.utils.groq_client import GroqClient
        from backend.utils.telemetry import active_metrics, start_metrics
        from backend.workflows.multi_agent_workflow import run_workflow
        from unittest.mock import PropertyMock

        def scenario(complex_query):
            def invoke(prompt, **kwargs):
                if "Query Router Agent" in prompt:
                    decision = "MULTI_AGENT_WORKFLOW" if complex_query else "DIRECT_RESPONSE"
                    return SimpleNamespace(content=json.dumps({"decision": decision}))
                if "Query Enhancement Agent" in prompt:
                    return SimpleNamespace(content="Plan a synthetic project")
                if "Planner Agent" in prompt:
                    return SimpleNamespace(content="Goal: Synthetic project\n1. Requirements\n2. Design")
                if "Critic Agent" in prompt:
                    return SimpleNamespace(content='{"score":9}')
                if "Memory Save Agent" in prompt:
                    return SimpleNamespace(content="SKIP_MEMORY")
                return SimpleNamespace(content="Synthetic useful findings; no factual quality claim.")

            model = Mock()
            model.invoke.side_effect = invoke
            metrics = start_metrics("audit-complex" if complex_query else "audit-direct")
            metric_token = active_metrics.set(metrics)
            event_token = chat_events.set(ChatEvents(metrics.activity, threading.Event(), streaming=False))
            try:
                with (patch.object(GroqClient, "model", new_callable=PropertyMock, return_value=model),
                      patch.object(nodes, "retrieve_memory", return_value=[[]]),
                      patch("backend.agents.worker_agents.research_agent.search_web", return_value="URL: https://example.invalid/synthetic\nContent: Synthetic.")):
                    result = run_workflow("Synthetic project" if complex_query else "Hello", "audit@example.invalid")
                self.assertEqual(result["completion_status"], "complete")
                self.assertEqual(metrics.llm_calls, 9 if complex_query else 3)
                self.assertEqual(model.invoke.call_count, metrics.llm_calls)
            finally:
                chat_events.reset(event_token)
                active_metrics.reset(metric_token)

        scenario(False)
        scenario(True)

    def test_skipped_memory_is_not_reported_as_used(self):
        from backend.workflows import multi_agent_workflow
        with patch.object(multi_agent_workflow, "run_graph", return_value={
            "router_decision": "MULTI_AGENT_WORKFLOW", "memory_context": "Retrieved but irrelevant",
            "memory_decision": "SKIP_MEMORY", "final_summary": "Answer", "completion_status": "complete",
        }):
            result = multi_agent_workflow.run_workflow("Synthetic question", "audit@example.invalid")
        self.assertFalse(result["metrics"]["memory_used"])


if __name__ == "__main__":
    unittest.main()
