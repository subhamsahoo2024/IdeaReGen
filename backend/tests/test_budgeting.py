import asyncio
from app.agents.nodes import clamp_text, MAX_RETRIEVAL_CONTEXT_CHARS, response_node
from app.agents.model_provider import _resolve_groq_model
from app.agents.prompts import build_mentor_messages
from app.agents.state import AgentState

def test_clamp_text():
    sample = "First sentence. Second sentence with detail. Third sentence here."
    clamped = clamp_text(sample, 30)
    assert clamped == "First sentence.", f"Got: {clamped}"
    assert clamp_text(sample, 100) == sample
    assert clamp_text("", 50) == ""
    assert clamp_text(sample, 0) == ""

    sample_para = "Paragraph one has content.\n\nParagraph two has more content."
    clamped_para = clamp_text(sample_para, 35)
    assert clamped_para == "Paragraph one has content.", f"Got: {clamped_para}"
    print("clamp_text tests passed!")

def test_groq_model_resolution():
    model = _resolve_groq_model()
    assert model == "openai/gpt-oss-120b", f"Expected openai/gpt-oss-120b, got {model}"
    print("Groq model resolution passed!")

async def test_history_pruning():
    long_history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"Message {i}"} for i in range(20)]
    state: AgentState = {
        "project_id": "test-p",
        "messages": long_history,
        "current_query": "What is next?",
        "retrieved_context": ["Some context excerpt"],
        "intent": "general",
    }
    result = await response_node(state)
    msgs = result["assembled_messages"]
    # 1 system + 6 history + 1 current user query = 8 messages
    assert len(msgs) == 8, f"Expected 8 messages, got {len(msgs)}"
    assert msgs[1].content == "Message 14", f"Expected Message 14, got {msgs[1].content}"
    assert msgs[-2].content == "Message 19", f"Expected Message 19, got {msgs[-2].content}"
    assert msgs[-1].content == "What is next?", f"Expected What is next?, got {msgs[-1].content}"
    print("History pruning tests passed!")

if __name__ == "__main__":
    test_clamp_text()
    test_groq_model_resolution()
    asyncio.run(test_history_pruning())
    print("All optimization tests passed successfully!")
