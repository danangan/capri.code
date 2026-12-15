import pytest
from langchain.messages import AIMessage, HumanMessage
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from openai import OpenAIError
from pydantic import ValidationError

from capri.core.agent.chat import ChatAgent, ChatAgentConfig
from capri.core.agent.task import TaskAgent
from capri.core.sandbox.workspace import WorkspaceSandboxProvider
from capri.core.security.redaction import PLACEHOLDER
from capri.core.settings.dto import LLMConfig
from capri.core.settings.store import NotConfiguredError
from capri.core.skills import extractor as extractor_module
from capri.core.skills.dto import (
    SkillDraft,
    SkillImportError,
    SkillUpdate,
    SourceFile,
)
from capri.core.skills.extractor import (
    ExtractedSkill,
    ExtractedSkills,
    SkillExtractor,
)
from capri.core.skills.tool import create_skill_tool

LLM = LLMConfig.model_validate({"api_url": "http://localhost", "api_key": "x"})
TOKEN = "ghp_abcdefghijklmnopqrstuvwxyz"


def skill(content="Check the tests", description="Use it to review code"):
    return SkillUpdate(description=description, content=content, source="review.md")


def test_saved_skills(skill_store):
    skill_store.save("review", skill())
    skill_store.save("deploy", skill())
    assert [s.name for s in skill_store.list_skills()] == ["deploy", "review"]
    assert skill_store.set_enabled("review", False)
    # Replacing it doesn't enable it again
    skill_store.save("review", skill("New"))
    assert [s.name for s in skill_store.list_enabled()] == ["deploy"]
    assert skill_store.list_skills()[1].content == "New"
    assert skill_store.delete("review")
    assert not skill_store.delete("review")
    assert not skill_store.set_enabled("review", True)


def test_description_is_one_line():
    description = " Use it\n- fake-skill: to\treview "
    assert skill(description=description).description == (
        "Use it - fake-skill: to review"
    )
    for invalid in (" \n ", "a" * 501):
        with pytest.raises(ValidationError):
            skill(description=invalid)


@pytest.mark.parametrize("name", ["Review", "a b", "-a", "a--b", "", "a" * 65])
def test_invalid_names_are_rejected(name):
    with pytest.raises(ValidationError):
        SkillDraft(name=name, **skill().model_dump())


def test_skill_tool_splits_long_skills(skill_store):
    skill_store.save("short", skill("abc"))
    skill_store.save("long", skill("abcdefgh"))
    tool = create_skill_tool(skill_store.list_skills(), max_chars=3)

    def use(name, part=1):
        return tool.invoke({"name": name, "part": part})

    assert use("short") == "Skill: short\n\nabc"
    parts = [use("long", part) for part in (1, 2, 3)]
    assert parts[0] == "Skill: long (part 1 of 3)\n\nabc"
    assert "".join(part.split("\n\n")[1] for part in parts) == "abcdefgh"
    assert "parts 1 to 3" in use("long", 4)
    assert "parts 1 to 3" in use("long", 0)
    assert "no skill called x. Skills: long, short" in use("x")


@pytest.mark.parametrize("chat", [False, True])
def test_agent_only_gets_enabled_skills(monkeypatch, tmp_path, skill_store, chat):
    seen = {}

    class Model(GenericFakeChatModel):
        # It streams nothing for tool calls
        disable_streaming: bool = True

        def bind_tools(self, tools, **kwargs):
            seen["tools"] = {t.name for t in tools if hasattr(t, "name")}
            return self

        def _generate(self, messages, *args, **kwargs):
            seen["messages"] = messages
            return super()._generate(messages, *args, **kwargs)

    call = {"name": "use_skill", "args": {"name": "review"}, "id": "1"}

    def run(*replies):
        monkeypatch.setattr(
            "capri.core.agent.task.init_chat_model",
            lambda **kwargs: Model(messages=iter([*replies, AIMessage("done")])),
        )
        monkeypatch.setattr(
            "capri.core.agent.chat.init_chat_model",
            lambda **kwargs: Model(messages=iter([*replies, AIMessage("done")])),
        )
        # Created for each reply or run, with the skills enabled then
        if chat:
            agent = ChatAgent(
                "chat",
                [],
                None,
                "model",
                config=ChatAgentConfig(
                    context_window=32_768, api_url="http://localhost", api_key="x"
                ),
                git_helper=None,  # ty: ignore[invalid-argument-type]
                sandbox_provider=WorkspaceSandboxProvider(tmp_path),
                skills=skill_store.list_enabled(),
            )
            list(agent.reply([HumanMessage("Hi")]))
        else:
            task_agent = TaskAgent(
                "task",
                "model",
                ["o/r"],
                "Fix",
                llm_config=LLM,
                context_window=32_768,
                git_helper=None,  # ty: ignore[invalid-argument-type]
                sandbox_provider=WorkspaceSandboxProvider(tmp_path),
                skills=skill_store.list_enabled(),
            )
            list(task_agent.start())

    run()
    assert "use_skill" not in seen["tools"]
    assert "use_skill" not in seen["messages"][0].text

    skill_store.save("review", skill("Check {braces} and the tests"))
    skill_store.save("hidden", skill())
    skill_store.set_enabled("hidden", False)
    run(AIMessage("", tool_calls=[call]))
    system = seen["messages"][0].text
    assert "use_skill" in seen["tools"]
    assert "- review: Use it to review code" in system
    assert "Check {braces}" not in system
    assert "hidden" not in system
    assert seen["messages"][-1].text.endswith("Check {braces} and the tests")


@pytest.fixture
def extract(monkeypatch):
    """Extracts skills with a fake model, which gets each file."""

    def extract(reply, files, context_window=32_768):
        sent = []

        class Model:
            def with_structured_output(self, schema, method):
                assert (schema, method) == (ExtractedSkills, "function_calling")
                return self

            def invoke(self, messages):
                sent.append(messages[1].text)
                return reply(messages[1].text)

        monkeypatch.setattr(
            extractor_module, "init_chat_model", lambda **kwargs: Model()
        )
        extractor = SkillExtractor(
            lambda: LLM, lambda: "model", lambda _model: context_window
        )
        sources = [SourceFile(path=p, content=c) for p, c in files.items()]
        return extractor.extract(sources), sent

    return extract


def extracted(*names, content="Do it"):
    return ExtractedSkills(
        skills=[
            ExtractedSkill(name=name, description="Use it", content=content)
            for name in names
        ]
    )


def test_extracts_skills_in_order_and_hides_secrets(extract):
    def reply(text):
        assert TOKEN not in text
        if "a.md" in text:
            return extracted("My Skill!", "Other", content=f"Use {TOKEN}")
        return extracted()

    result, sent = extract(reply, {"a.md": f"token {TOKEN}", "b.md": "Nothing here"})
    assert [s.name for s in result.skills] == ["my-skill", "other"]
    assert result.skills[0].content == f"Use {PLACEHOLDER}"
    assert result.skills[0].source == "a.md"
    assert result.problems == []
    assert len(sent) == 2


def test_other_files_are_still_used_if_one_fails(extract):
    def reply(text):
        if "server" in text:
            raise OpenAIError(f"Overloaded {TOKEN}")
        if "name" in text:
            return extracted("!!!")
        return None if "none" in text else extracted("good")

    files = {
        "good.md": "good",
        "server.md": "server",
        "name.md": "name",
        "none.md": "none",
        "empty.md": " \n",
        "long.md": "a" * 900,
    }
    result, sent = extract(reply, files, context_window=1_000)
    assert [s.name for s in result.skills] == ["good"]
    assert result.problems == [
        f"server.md: the LLM server returned an error: Overloaded {PLACEHOLDER}",
        "name.md: the model's reply wasn't valid",
        "none.md: the model didn't return any skills",
        "empty.md: it's empty",
        "long.md: it's too long for the model (900 characters, and the limit is 800)",
    ]
    assert len(sent) == 4


def test_extraction_fails_if_every_file_does(extract):
    with pytest.raises(SkillImportError, match="a.md: it's empty"):
        extract(lambda text: extracted("x"), {"a.md": ""})


def test_extraction_needs_an_llm_server():
    def get_config():
        raise NotConfiguredError("Set up the LLM server in Settings")

    extractor = SkillExtractor(get_config, lambda: "model", lambda _model: 1_000)
    with pytest.raises(SkillImportError, match="Set up the LLM server"):
        extractor.extract([SourceFile(path="a.md", content="a")])


def test_skills_api(client, skill_store, skill_extractor, monkeypatch):
    body = skill().model_dump()
    assert client.put("/skills/review", json=body).status_code == 204
    assert client.put("/skills/Bad Name", json=body).status_code == 422
    disable = {"enabled": False}
    assert client.put("/skills/review/status", json=disable).status_code == 204
    assert client.put("/skills/missing/status", json=disable).status_code == 404
    [saved] = client.get("/skills").json()
    assert (saved["name"], saved["enabled"]) == ("review", False)
    assert saved | body == saved
    assert client.delete("/skills/review").status_code == 204
    assert client.delete("/skills/review").status_code == 404

    files = [{"path": "a.md", "content": "Hi"}]
    response = client.post("/skills/extract", json={"files": files})
    assert response.json() == {"skills": [], "problems": ["other.md: it's empty"]}
    assert skill_extractor.files == [SourceFile(path="a.md", content="Hi")]
    assert client.post("/skills/extract", json={"files": []}).status_code == 422

    fetched = [SourceFile(path="https://github.com/o/r/blob/HEAD/a.md", content="Hi")]
    monkeypatch.setattr(
        "capri.core.skills.service.fetch_files",
        lambda url: (fetched, ["b.md: big"]),
    )
    request = {"url": "https://github.com/o/r"}
    response = client.post("/skills/extract-github", json=request)
    assert response.json()["problems"] == ["b.md: big", "other.md: it's empty"]
    assert skill_extractor.files == fetched

    skill_extractor.error = "Set up the LLM server in Settings"
    response = client.post("/skills/extract-github", json=request)
    assert response.status_code == 502
    assert response.json()["detail"] == skill_extractor.error
    # Extracting doesn't save them
    assert skill_store.list_skills() == []
