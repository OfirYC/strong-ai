import json
import asyncio
import hashlib
import os
import secrets
import httpx
import pytest
from bson import ObjectId
from mongomock_motor import AsyncMongoMockClient
from jsonschema import Draft202012Validator

os.environ.setdefault("MONGO_URL", "mongodb://localhost")
os.environ.setdefault("OPENROUTER_API_KEY", "test")
import server
from stronger_mcp import catalog, preserve_history
from models import WorkoutSessionUpdate


def test_catalog():
    tools = list(catalog())
    assert len(tools) == 40
    for tool in tools:
        if "delete" in tool.name:
            assert tool.name in {"schedule__delete_workout", "template__delete"}
            assert (
                tool.annotations.destructiveHint and not tool.annotations.readOnlyHint
            )
        Draft202012Validator.check_schema(tool.inputSchema)


def test_history():
    old = {"exercises": [{"exercise_id": "a", "sets": [{"reps": 5}]}]}
    for exercises in ([], None, [{"exercise_id": "a", "order": 0, "sets": []}]):
        with pytest.raises(ValueError):
            preserve_history(old, WorkoutSessionUpdate(exercises=exercises))


def test_transport(monkeypatch):
    async def exercise():
        db = AsyncMongoMockClient().test
        monkeypatch.setattr(server, "db", db)
        uid = str(ObjectId())
        await db.users.insert_one({"_id": ObjectId(uid), "email": "test@example.org"})
        key = "str_" + secrets.token_hex(32)
        await db.mcp_keys.insert_one(
            {
                "_id": hashlib.sha256(key.encode()).hexdigest(),
                "revoked": False,
                "user_id": uid,
            }
        )
        other = (await db.workouts.insert_one({"user_id": str(ObjectId())})).inserted_id
        async with server.app.router.lifespan_context(server.app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server.app), base_url="https://test"
        ) as client:
            assert (await client.post("/mcp")).status_code == 401
            client.headers.update(
                {
                    "Accept": "application/json, text/event-stream",
                    "Authorization": "Bearer " + key,
                }
            )

            async def rpc(method, **params):
                response = await client.post(
                    "/mcp",
                    json={
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": method,
                        "params": params,
                    },
                )
                return response.json()["result"]

            async def call(tool_name, **args):
                return await rpc("tools/call", name=tool_name, arguments=args)

            assert (
                await rpc(
                    "initialize",
                    protocolVersion="2025-06-18",
                    capabilities={},
                    clientInfo={"name": "test", "version": "1"},
                )
            )["serverInfo"]["name"] == "Stronger"
            assert len((await rpc("tools/list"))["tools"]) == 40
            assert (await call("workout_get", workout_id=str(other)))["isError"]
            assert (await call("workouts_list", user_id="another"))["isError"]
            assert (await call("delete_note"))["isError"]
            result = await call("workout_start", name="Test")
            assert not result["isError"], result
            assert await db.workouts.count_documents({"user_id": uid}) == 1

            async def success(tool, **params):
                reply = await call(tool, **params)
                assert not reply["isError"], reply
                return json.loads(reply["content"][0]["text"])

            template = (await db.templates.insert_one({"user_id": uid})).inserted_id
            plan = await success(
                "schedule__add_workout",
                date="2099-02-01",
                name="Test",
                template_id=str(template),
            )
            pid = plan["id"]
            assert (await call("template__delete", template_id=str(template)))[
                "isError"
            ]
            await success("schedule__update_workout", workout_id=pid, name="Edited")
            assert (await success("schedule_list"))[0]["name"] == "Edited"
            await success("schedule__delete_workout", workout_id=pid)
            assert not await success("schedule_list")
            await success("template__delete", template_id=str(template))
            for change in [
                {"date": "2000-01-01"},
                {"user_id": str(ObjectId())},
                {"status": "completed"},
                {"is_override": True},
                {"workout_session_id": "linked"},
                {},
            ]:
                doc = {
                    "date": "2099-02-02",
                    "status": "planned",
                    "user_id": uid,
                    **change,
                }
                item = (await db.planned_workouts.insert_one(doc)).inserted_id
                if not change:
                    await db.workouts.insert_one(
                        {"user_id": uid, "planned_workout_id": f"{item}:2099-02-02"}
                    )
                assert (await call("schedule__delete_workout", workout_id=str(item)))[
                    "isError"
                ]
                assert await db.planned_workouts.find_one({"_id": item})
            parent = (
                await db.planned_workouts.insert_one(
                    {"user_id": uid, "is_recurring": True, "name": "Run"}
                )
            ).inserted_id
            for notes in ("original", "edit"):
                result = await call(
                    "schedule__patch_occurrence",
                    series_id=str(parent),
                    date="2026-10-01",
                    notes=notes,
                )
                assert not result["isError"], result
                doc = await db.planned_workouts.find_one(
                    {"is_override": True, "recurrence_parent_id": str(parent)}
                )
                if notes == "original":
                    original = doc["_id"]
                assert doc["_id"] == original and doc["notes"] == notes
            await db.mcp_keys.update_one({}, {"$set": {"revoked": True}})
            assert (await client.post("/mcp")).status_code == 401

    asyncio.run(exercise())
