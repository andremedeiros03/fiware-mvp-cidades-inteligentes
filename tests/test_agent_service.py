
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.services import agent_service as agent


@pytest.fixture(autouse=True)
def force_groq_for_legacy_tests(monkeypatch):
    """Isola os testes legados da configuracao do terminal."""
    monkeypatch.setenv("LLM_PROVIDER", "groq")


def make_response(content=None, tool_calls=None):

    message = SimpleNamespace(
        content=content,
        tool_calls=tool_calls,
    )

    return SimpleNamespace(
        model="openai/gpt-oss-120b",
        choices=[
            SimpleNamespace(
                message=message,
                finish_reason=(
                    "tool_calls" if tool_calls else "stop"
                ),
            )
        ],
        usage=SimpleNamespace(
            prompt_tokens=100,
            completion_tokens=50,
            total_tokens=150,
        ),
    )


def make_tool_call(name, arguments="{}", call_id="call_1"):

    return SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(
            name=name,
            arguments=arguments,
        ),
    )


def mock_client(monkeypatch, responses):

    client = Mock()

    client.chat.completions.create.side_effect = responses

    monkeypatch.setattr(
        agent,
        "get_client",
        lambda: client,
    )

    return client


def test_agent_without_tools(monkeypatch):

    mock_client(
        monkeypatch,
        [make_response(content="Informe as coordenadas.")]
    )

    result = agent.run_agent(
        "Qual a melhor rota entre dois locais?"
    )

    assert result["tool_calls_count"] == 0
    assert result["tools_used"] == []
    assert result["usage"]["total_tokens"] == 150


def test_agent_current_traffic(monkeypatch):

    client = mock_client(
        monkeypatch,
        [
            make_response(
                tool_calls=[
                    make_tool_call("analyze_current_traffic")
                ]
            ),
            make_response(
                content="Nevaldo Rocha possui 100%."
            ),
        ]
    )

    execute = Mock(
        return_value={
            "ok": True,
            "data": {
                "corridor": "nevaldo-rocha",
                "congestion_pct": 100,
            },
        }
    )

    monkeypatch.setattr(
        agent,
        "execute_tool",
        execute,
    )

    result = agent.run_agent(
        "Qual corredor esta mais congestionado?"
    )

    execute.assert_called_once_with(
        "analyze_current_traffic",
        {},
    )

    assert result["tools_used"] == [
        "analyze_current_traffic"
    ]

    assert result["tool_calls_count"] == 1
    assert result["successful_tool_calls"] == 1
    assert result["usage"]["total_tokens"] == 300

    assert client.chat.completions.create.call_count == 2


def test_agent_multiple_tools(monkeypatch):

    mock_client(
        monkeypatch,
        [
            make_response(
                tool_calls=[
                    make_tool_call("analyze_current_traffic")
                ]
            ),
            make_response(
                tool_calls=[
                    make_tool_call(
                        "analyze_historical_traffic",
                        '{"start":"2026-11-27T00:00:00-03:00",'
                        '"end":"2026-11-28T00:00:00-03:00"}',
                        call_id="call_2",
                    )
                ]
            ),
            make_response(
                content="Comparacao concluida."
            ),
        ]
    )

    monkeypatch.setattr(
        agent,
        "execute_tool",
        Mock(return_value={"ok": True, "data": {}}),
    )

    result = agent.run_agent(
        "Compare o trafego atual com o historico."
    )

    assert result["tools_used"] == [
        "analyze_current_traffic",
        "analyze_historical_traffic",
    ]

    assert result["successful_tool_calls"] == 2
    assert result["tool_calls_count"] == 2
    assert result["usage"]["total_tokens"] == 450


def test_agent_tool_failure(monkeypatch):

    mock_client(
        monkeypatch,
        [
            make_response(
                tool_calls=[
                    make_tool_call("analyze_current_traffic")
                ]
            ),
            make_response(
                content="Dados indisponiveis."
            ),
        ]
    )

    monkeypatch.setattr(
        agent,
        "execute_tool",
        Mock(
            return_value={
                "ok": False,
                "error": "Servico indisponivel.",
            }
        ),
    )

    result = agent.run_agent(
        "Qual o trafego atual?"
    )

    assert result["tool_calls_count"] == 1
    assert result["successful_tool_calls"] == 0


def test_empty_question():

    with pytest.raises(ValueError):
        agent.run_agent("   ")


def test_question_length_limit():

    with pytest.raises(ValueError):
        agent.run_agent("a" * 4001)


def test_empty_model_response(monkeypatch):

    mock_client(
        monkeypatch,
        [make_response(content=None)]
    )

    with pytest.raises(RuntimeError):
        agent.run_agent("Analise o trafego.")
