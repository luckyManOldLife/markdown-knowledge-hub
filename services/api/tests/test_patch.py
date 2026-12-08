from dataclasses import dataclass

from knowledge_hub.assistant import KnowledgeAssistant
from knowledge_hub.config import Settings


@dataclass
class FakeCompletion:
    model: str
    content: str
    total_tokens: int = 12


class FakeChat:
    chat_model = "fake-chat"

    def __init__(self, content: str) -> None:
        self.content = content
        self.messages: list[dict[str, str]] = []

    def complete(self, messages: list[dict[str, str]]) -> FakeCompletion:
        self.messages = messages
        return FakeCompletion(model=self.chat_model, content=self.content)


def test_generate_patch_strips_accidental_markdown_fence() -> None:
    chat = FakeChat("```markdown\n# Updated\n\nbody\n```")
    assistant = KnowledgeAssistant(Settings(_env_file=None), object(), chat)  # type: ignore[arg-type]

    result = assistant.generate_patch(
        path="note.md",
        original_content="# Original\n\nbody\n",
        instruction="更新标题",
        base_etag='"base"',
    )

    assert result.proposed_content == "# Updated\n\nbody"
    assert result.base_etag == '"base"'
    assert "<mkh-note>" in chat.messages[1]["content"]
    assert "更新标题" in chat.messages[1]["content"]


def test_generate_patch_rejects_blank_provider_document() -> None:
    assistant = KnowledgeAssistant(
        Settings(_env_file=None),
        object(),
        FakeChat("   "),  # type: ignore[arg-type]
    )

    try:
        assistant.generate_patch(
            path="note.md",
            original_content="# Original\n",
            instruction="更新标题",
            base_etag='"base"',
        )
    except ValueError as error:
        assert str(error) == "Patch provider returned an empty document"
    else:
        raise AssertionError("expected blank patch to be rejected")
