"""历史缺陷回归：使用虚构数据和模拟外部依赖，无真实服务请求。"""

import asyncio
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, PropertyMock, patch

from langchain_core.messages import AIMessage

from credit_risk_system.agents.rag_agent import RAGAgent
from credit_risk_system.agents.resume import state
from credit_risk_system.config.settings import settings
from credit_risk_system.core import llm_factory, mcp_client
from credit_risk_system.core.async_pipeline import AsyncRiskPipeline
from credit_risk_system.core.data_layer import MilvusStore, MinioStore
from credit_risk_system.core.mcp_client import MCPClient
from credit_risk_system.core.rag_store import Chunk
from credit_risk_system.models import risk
from main import build_demo_cases


class PipelineQualityTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_final_decision_counts_only_failure(self):
        pipe = AsyncRiskPipeline()
        app = build_demo_cases()["normal"]
        ctx = state.PipelineContext(application=app)
        with patch.object(pipe, "_run_graph", new=AsyncMock(return_value=ctx)):
            app_id = await pipe.submit(app, owner_id="test-owner")
            subscription = pipe.subscribe_events(app_id, owner_id="test-owner")
            self.assertIsNotNone(subscription)
            queue, unsubscribe = subscription
            self.addCleanup(unsubscribe)
            self.assertIsNone(await pipe.wait(app_id, owner_id="test-owner"))
        status = await pipe.get_status(app_id, owner_id="test-owner")
        self.assertIsNotNone(status)
        assert status is not None
        self.assertEqual(status["status"], "FAILED")
        self.assertNotIn("final_decision", status)
        stats = await pipe.stats()
        self.assertEqual((stats["completed"], stats["failed"]), (0, 1))
        events = []
        while not queue.empty():
            events.append(queue.get_nowait()["event"])
        self.assertEqual(events, ["submitted", "processing", "failed"])

    async def test_present_final_decision_counts_only_success(self):
        pipe = AsyncRiskPipeline()
        app = build_demo_cases()["normal"]
        final = state.FinalDecision(
            application_id=app.application_id, decision=state.FinalStatus.APPROVED
        )
        ctx = state.PipelineContext(application=app, final_decision=final)
        with patch.object(pipe, "_run_graph", new=AsyncMock(return_value=ctx)):
            app_id = await pipe.submit(app)
            self.assertEqual(await pipe.wait(app_id), final)
        stats = await pipe.stats()
        self.assertEqual((stats["completed"], stats["failed"]), (1, 0))

    async def test_graph_timeout_counts_only_timeout(self):
        pipe = AsyncRiskPipeline()
        app = build_demo_cases()["normal"]
        with patch.object(pipe, "_run_graph", new=AsyncMock(side_effect=TimeoutError)):
            app_id = await pipe.submit(app)
            self.assertIsNone(await pipe.wait(app_id))
        status = await pipe.get_status(app_id)
        assert status is not None
        self.assertEqual(status["status"], "TIMEOUT")
        stats = await pipe.stats()
        self.assertEqual((stats["completed"], stats["failed"], stats["timed_out"]), (0, 0, 1))

    async def test_rag_accepts_text_blocks_and_empty_output(self):
        agent = RAGAgent()
        chunks = [Chunk("测试知识", "虚构知识正文", "fixture.md")]
        responses = [
            (AIMessage(content="  文本  "), "文本"),
            (AIMessage(content=[{"type": "text", "text": "内容块"}, "测试"]), "内容块测试"),
            (AIMessage(content=[{"type": "image_url", "image_url": "unused"}]), None),
        ]
        for message, expected in responses:
            with self.subTest(expected=expected):
                client = Mock(ainvoke=AsyncMock(return_value=message))
                with (
                    patch.object(llm_factory, "get_llm", return_value=client),
                    patch.object(
                        llm_factory, "get_llm_semaphore", return_value=asyncio.Semaphore(1)
                    ),
                ):
                    answer = await agent._llm_answer({"history": []}, "测试提问", chunks)
                self.assertEqual(answer, expected)


class AdapterQualityTests(unittest.TestCase):
    def test_legacy_model_exports_are_same_classes(self):
        for name in risk.__all__:
            with self.subTest(name=name):
                self.assertIs(getattr(risk, name), getattr(state, name))

    def test_minio_releases_connection_on_read_success_and_failure(self):
        with (
            tempfile.TemporaryDirectory() as temp,
            patch.multiple(settings, MINIO_ENABLED=False, DATA_DIR=Path(temp)),
        ):
            store = MinioStore()
            self.assertEqual(store.get_bytes("missing"), None)
            store.save_bytes("local/test", b"test")
            self.assertEqual(store.get_bytes("local/test"), b"test")
            for failure in (False, True):
                with self.subTest(failure=failure):
                    response = Mock()
                    if failure:
                        response.read.side_effect = OSError("test")
                    else:
                        response.read.return_value = b"remote"
                    client = Mock()
                    client.get_object.return_value = response
                    with patch.multiple(store, _mock=False, _client=client):
                        self.assertEqual(store.get_bytes("remote"), None if failure else b"remote")
                    response.close.assert_called_once()
                    response.release_conn.assert_called_once()

    def test_mock_vector_topk_sorted(self):
        with patch.object(settings, "MILVUS_ENABLED", False):
            app = build_demo_cases()["normal"]
            result = MilvusStore().search_similar(app, {}, {}, 0, 0, top_k=2)
        self.assertEqual(len(result), 2)
        self.assertGreaterEqual(result[0]["similarity"], result[1]["similarity"])
        self.assertTrue(all(0 <= item["similarity"] <= 1 for item in result))

    def test_mcp_handshake_and_tool_list(self):
        proc = Mock(
            stdin=io.StringIO(),
            stdout=io.StringIO(
                '{"id":1,"result":{}}\n{"id":2,"result":{"tools":[{"name":"fixture"}]}}\n'
            ),
        )
        proc.poll.return_value = None
        with patch("subprocess.Popen", return_value=proc):
            client = MCPClient("fixture", ["unused"])
            self.addCleanup(client.close)
        self.assertEqual(client.list_tools(), [{"name": "fixture"}])
        messages = [json.loads(line) for line in proc.stdin.getvalue().splitlines()]
        self.assertEqual(
            [message["method"] for message in messages],
            ["initialize", "notifications/initialized", "tools/list"],
        )

    def test_mcp_handshake_failure_reclaims_process(self):
        proc = Mock(stdin=io.StringIO(), stdout=io.StringIO(""))
        proc.poll.return_value = None
        with patch("subprocess.Popen", return_value=proc), self.assertRaises(ConnectionError):
            MCPClient("fixture", ["unused"])
        proc.terminate.assert_called_once()
        proc.wait.assert_called_once_with(timeout=2)
        self.assertTrue(proc.stdin.closed and proc.stdout.closed)

    def test_mcp_partial_registration_is_not_published(self):
        client = Mock()
        client.list_tools.return_value = [{"name": "fixture"}, None]
        with (
            patch.object(
                type(settings),
                "MCP_SERVERS",
                new_callable=PropertyMock,
                return_value=[{"name": "fixture", "command": ["unused"]}],
            ),
            patch.object(mcp_client, "_mcp_tools", None),
            patch.object(mcp_client, "MCPClient", return_value=client),
        ):
            self.assertEqual(mcp_client.get_mcp_tools(), {})
        client.close.assert_called_once()

    def test_llm_factory_missing_key_and_explicit_configuration(self):
        client = Mock()
        with patch.multiple(llm_factory, _llm_instance=None, _llm_inited=False):
            with patch.object(settings, "LLM_API_KEY", ""):
                self.assertIsNone(llm_factory.get_llm(force_reload=True))
            with (
                patch.multiple(
                    settings,
                    LLM_API_KEY="test-only",
                    LLM_BASE_URL="https://test.invalid/v1",
                    LLM_MODEL="fixture",
                    LLM_TEMPERATURE=0.0,
                ),
                patch("langchain_openai.ChatOpenAI", return_value=client) as constructor,
            ):
                self.assertIs(llm_factory.get_llm(force_reload=True), client)
                self.assertIs(llm_factory.get_llm(), client)
                constructor.assert_called_once()
                kwargs = constructor.call_args.kwargs
                self.assertEqual(kwargs["api_key"].get_secret_value(), "test-only")
                self.assertEqual(kwargs["base_url"], "https://test.invalid/v1")
                self.assertEqual(kwargs["model"], "fixture")
