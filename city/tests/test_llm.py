import json
from unittest import mock

import httpx
from django.test import TestCase, override_settings

from city import llm
from city.models import MemoryNode


def fake_client(handler):
    """Replace llm._client with one that answers from `handler` instead of the network."""
    return mock.patch.object(llm, "_client", lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


async def read_stream(response) -> list[dict]:
    chunks = [c async for c in response.streaming_content]
    return [json.loads(line) for line in b"".join(chunks).decode().splitlines() if line.strip()]


TAGS = {"models": [
    {"name": "gemma4:12b", "size": 8021618941,
     "details": {"parameter_size": "11.9B", "quantization_level": "Q4_K_M", "family": "gemma4"},
     "capabilities": ["completion", "tools", "thinking"]},
    {"name": "qwen3:14b", "size": 9000000000, "details": {"parameter_size": "14.8B"}, "capabilities": ["completion"]},
]}


def ndjson(*objs) -> bytes:
    return b"".join((json.dumps(o) + "\n").encode() for o in objs)


class ModelListTests(TestCase):
    async def test_lists_installed_models(self):
        def handler(request):
            assert request.url.path == "/api/tags"
            return httpx.Response(200, json=TAGS)
        with fake_client(handler):
            data = (await self.async_client.get("/api/llm/models/")).json()
        self.assertTrue(data["available"])
        self.assertEqual([m["name"] for m in data["models"]], ["gemma4:12b", "qwen3:14b"])
        self.assertEqual(data["models"][0]["parameters"], "11.9B")
        self.assertIn("thinking", data["models"][0]["capabilities"])

    async def test_ollama_down_is_reported_not_raised(self):
        def handler(request):
            raise httpx.ConnectError("refused")
        with fake_client(handler):
            r = await self.async_client.get("/api/llm/models/")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()["available"])
        self.assertIn("Cannot reach Ollama", r.json()["error"])


class ChatTests(TestCase):
    def setUp(self):
        MemoryNode.objects.create(path="system/alfred.md", title="Alfred Core")

    async def post(self, body):
        return await self.async_client.post("/api/llm/chat/", data=json.dumps(body), content_type="application/json")

    async def test_streams_deltas_then_done_with_persona_context(self):
        seen = {}

        def handler(request):
            seen["payload"] = json.loads(request.content)
            return httpx.Response(200, content=ndjson(
                {"message": {"content": "Good "}, "done": False},
                {"message": {"content": "evening, sir."}, "done": False},
                {"message": {"content": ""}, "done": True, "eval_count": 5, "eval_duration": 100, "model": "gemma4:12b"},
            ))
        with fake_client(handler):
            r = await self.post({"model": "gemma4:12b", "messages": [{"role": "user", "content": "Hello"}]})
            lines = await read_stream(r)
        self.assertEqual("".join(l.get("delta", "") for l in lines), "Good evening, sir.")
        self.assertTrue(lines[-1]["done"])
        self.assertEqual(lines[-1]["eval_count"], 5)
        system = seen["payload"]["messages"][0]
        self.assertEqual(system["role"], "system")
        self.assertIn("Alfred", system["content"])
        self.assertIn("system/alfred.md", system["content"])  # the city summary is included
        self.assertIs(seen["payload"]["think"], False)

    async def test_persona_off_sends_only_the_conversation(self):
        seen = {}

        def handler(request):
            seen["payload"] = json.loads(request.content)
            return httpx.Response(200, content=ndjson({"message": {"content": "ok"}, "done": True}))
        with fake_client(handler):
            r = await self.post({"model": "m", "persona": False, "messages": [{"role": "user", "content": "Hi"}]})
            await read_stream(r)
        self.assertEqual([m["role"] for m in seen["payload"]["messages"]], ["user"])

    async def test_retries_without_think_for_models_that_reject_it(self):
        calls = []

        def handler(request):
            payload = json.loads(request.content)
            calls.append("think" in payload)
            if "think" in payload:
                return httpx.Response(400, json={"error": "\"m\" does not support thinking"})
            return httpx.Response(200, content=ndjson({"message": {"content": "fine"}, "done": True}))
        with fake_client(handler):
            lines = await read_stream(await self.post({"model": "m", "messages": [{"role": "user", "content": "Hi"}]}))
        self.assertEqual(calls, [True, False])
        self.assertEqual(lines[0]["delta"], "fine")

    async def test_unknown_model_error_is_streamed(self):
        def handler(request):
            return httpx.Response(404, json={"error": "model 'nope' not found"})
        with fake_client(handler):
            lines = await read_stream(await self.post({"model": "nope", "messages": [{"role": "user", "content": "Hi"}]}))
        self.assertIn("model 'nope' not found", lines[0]["error"])

    async def test_ollama_down_is_streamed_as_error(self):
        def handler(request):
            raise httpx.ConnectError("refused")
        with fake_client(handler):
            lines = await read_stream(await self.post({"model": "m", "messages": [{"role": "user", "content": "Hi"}]}))
        self.assertIn("Cannot reach Ollama", lines[0]["error"])

    async def test_bad_requests_are_400(self):
        self.assertEqual((await self.post({"messages": [{"role": "user", "content": "Hi"}]})).status_code, 400)
        self.assertEqual((await self.post({"model": "m", "messages": []})).status_code, 400)
        self.assertEqual((await self.post({"model": "m", "messages": [{"role": "system", "content": "x"}]})).status_code, 400)
        self.assertEqual((await self.post({"model": "m", "messages": [{"role": "assistant", "content": "x"}]})).status_code, 400)
        bad = await self.async_client.post("/api/llm/chat/", data="{", content_type="application/json")
        self.assertEqual(bad.status_code, 400)

    @override_settings(AGENTOS_API_TOKEN="tok")
    async def test_token_required_when_configured(self):
        r = await self.post({"model": "m", "messages": [{"role": "user", "content": "Hi"}]})
        self.assertEqual(r.status_code, 401)


class VoiceAndHealthTests(TestCase):
    async def test_voice_status_lists_voices(self):
        def handler(request):
            assert request.url.path == "/elevenlabs/v1/voices"
            return httpx.Response(200, json={"voices": [{"voice_id": "default", "name": "Default"}, {"voice_id": "v1", "name": "Alfred"}]})
        with fake_client(handler):
            data = (await self.async_client.get("/api/voice/status/")).json()
        self.assertTrue(data["available"])
        self.assertEqual([v["name"] for v in data["voices"]], ["Default", "Alfred"])

    async def test_voice_status_offline(self):
        def handler(request):
            raise httpx.ConnectError("refused")
        with fake_client(handler):
            data = (await self.async_client.get("/api/voice/status/")).json()
        self.assertFalse(data["available"])

    def test_health_needs_no_token(self):
        with self.settings(AGENTOS_API_TOKEN="tok"):
            r = self.client.get("/api/health/")
        self.assertEqual(r.json(), {"ok": True})



class AlfredAssignsTests(TestCase):
    def setUp(self):
        from city.models import Agent
        node = MemoryNode.objects.create(path="Gotham/Agents/Copilot/nightwing/nightwing.agent.md", title="nightwing")
        Agent.objects.create(name="Nightwing · Copilot", slug="copilot-nightwing", provider="Copilot",
                             description="Read-only research specialist.", config_path=node.path)

    async def test_tool_call_becomes_an_assign_line(self):
        seen = {}

        def handler(request):
            seen["payload"] = json.loads(request.content)
            return httpx.Response(200, content=ndjson(
                {"message": {"content": "", "tool_calls": [{"function": {"name": "assign_to_crew",
                    "arguments": {"request": "Check recently changed files and report"}}}]}, "done": False},
                {"message": {"content": "Very good, sir."}, "done": True},
            ))
        with fake_client(handler):
            r = await self.async_client.post("/api/llm/chat/", data=json.dumps(
                {"model": "m", "messages": [{"role": "user", "content": "Have Nightwing check recent changes"}]}),
                content_type="application/json")
            lines = await read_stream(r)
        self.assertEqual(lines[0], {"assign": "Check recently changed files and report"})
        self.assertEqual(seen["payload"]["tools"][0]["function"]["name"], "assign_to_crew")
        self.assertIn("Nightwing · Copilot: Read-only research specialist.", seen["payload"]["messages"][0]["content"])

    async def test_no_crew_means_no_tool(self):
        from city.models import Agent
        await Agent.objects.all().adelete()
        seen = {}

        def handler(request):
            seen["payload"] = json.loads(request.content)
            return httpx.Response(200, content=ndjson({"message": {"content": "ok"}, "done": True}))
        with fake_client(handler):
            r = await self.async_client.post("/api/llm/chat/", data=json.dumps(
                {"model": "m", "messages": [{"role": "user", "content": "Hi"}]}), content_type="application/json")
            await read_stream(r)
        self.assertNotIn("tools", seen["payload"])
