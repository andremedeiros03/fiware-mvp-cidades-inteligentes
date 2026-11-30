from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from google.genai import types
from backend.services import gemini_service as gemini
from backend.services import agent_service as agent


def reply(*parts, finish='STOP'):
    return SimpleNamespace(
        candidates=[SimpleNamespace(content=types.Content(role='model', parts=list(parts)), finish_reason=finish)],
        usage_metadata=SimpleNamespace(prompt_token_count=100, candidates_token_count=20,
                                       thoughts_token_count=5, total_token_count=125),
        model_version='gemini-test')


def call(name='analyze_current_traffic', args=None, call_id='call_1'):
    return types.Part(function_call=types.FunctionCall(name=name, args=args or {}, id=call_id),
                      thought_signature=b'test-signature')


def text(value='Resposta concluida.'):
    return types.Part.from_text(text=value)


def mock_client(monkeypatch, responses):
    client = Mock()
    captured = []
    iterator = iter(responses)
    def generate(**kwargs):
        # Snapshot the list: the real agent appends to it after each call.
        captured.append((list(kwargs['contents']), kwargs['config']))
        response = next(iterator)
        if isinstance(response, Exception):
            raise response
        return response
    client.models.generate_content.side_effect = generate
    monkeypatch.setattr(gemini, 'get_gemini_client', lambda: client)
    return client, captured


def test_eight_function_declarations():
    declared = gemini.build_gemini_tools()[0].function_declarations
    assert len(declared) == 8
    assert {d.name for d in declared} == {t['function']['name'] for t in gemini.TOOLS}


def test_missing_key(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    with pytest.raises(RuntimeError, match='GEMINI_API_KEY'):
        gemini.get_gemini_client()


@pytest.mark.parametrize('question', ['', '   ', 'a' * 4001])
def test_invalid_question(monkeypatch, question):
    client = Mock()
    monkeypatch.setattr(gemini, 'get_gemini_client', client)
    with pytest.raises(ValueError):
        gemini.run_gemini_agent(question, 'prompt')
    client.assert_not_called()


def test_tool_call_preserves_signature(monkeypatch):
    first = reply(call())
    client, captured = mock_client(monkeypatch, [first, reply(text())])
    execute = Mock(return_value={'ok': True, 'data': {'congestion_pct': 0}})
    monkeypatch.setattr(gemini, 'execute_tool', execute)
    result = gemini.run_gemini_agent('Qual o trafego?', 'prompt')
    execute.assert_called_once_with('analyze_current_traffic', {})
    assert result['provider'] == 'Gemini'
    assert result['successful_tool_calls'] == 1
    assert result['usage']['total_tokens'] == 250
    assert result['usage']['thought_tokens'] == 10
    assert result['finish_reason'] == 'stop'
    contents, config = captured[1]
    assert contents[1] is first.candidates[0].content
    assert contents[1].parts[0].thought_signature == b'test-signature'
    response = contents[2].parts[0].function_response
    assert response.name == 'analyze_current_traffic'
    assert response.id == 'call_1'
    assert response.response == result['tool_history'][0]['result']
    assert config.automatic_function_calling.disable is True
    client.close.assert_called_once()


def test_multiple_calls_and_tool_failure(monkeypatch):
    args = {'start': '2026-11-27T00:00:00-03:00', 'end': '2026-11-28T00:00:00-03:00'}
    first = reply(call('analyze_hourly_traffic', args), call('compare_weekday_weekend', args, 'call_2'))
    client, captured = mock_client(monkeypatch, [first, reply(text())])
    execute = Mock(side_effect=[{'ok': True, 'data': {}}, {'ok': False, 'error': 'Falha'}])
    monkeypatch.setattr(gemini, 'execute_tool', execute)
    result = gemini.run_gemini_agent('Compare', 'prompt')
    assert result['tools_used'] == ['analyze_hourly_traffic', 'compare_weekday_weekend']
    assert result['tool_calls_count'] == 2 and result['successful_tool_calls'] == 1
    assert len(captured[1][0][2].parts) == 2
    assert execute.call_args_list[1].args == ('compare_weekday_weekend', args)
    client.close.assert_called_once()


def test_limit_blocks_tool_execution(monkeypatch):
    client, captured = mock_client(monkeypatch, [reply(call())])
    execute = Mock()
    monkeypatch.setattr(gemini, 'execute_tool', execute)
    with pytest.raises(RuntimeError, match='Limite'):
        gemini.run_gemini_agent('Consulta', 'prompt', max_tool_rounds=0)
    assert captured[0][1].tool_config.function_calling_config.mode == 'NONE'
    execute.assert_not_called()
    client.close.assert_called_once()


def test_client_closed_on_failure(monkeypatch):
    client, _ = mock_client(monkeypatch, [RuntimeError('falha externa')])
    with pytest.raises(RuntimeError, match='falha externa'):
        gemini.run_gemini_agent('Consulta', 'prompt')
    client.close.assert_called_once()


def test_truncated_answer(monkeypatch):
    client, _ = mock_client(monkeypatch, [reply(text(), finish='MAX_TOKENS')])
    result = gemini.run_gemini_agent('Consulta', 'prompt')
    assert result['finish_reason'] == 'length'
    client.close.assert_called_once()


def test_provider_dispatch(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'gemini')
    fake = Mock(return_value={'provider': 'Gemini'})
    monkeypatch.setattr(gemini, 'run_gemini_agent', fake)
    groq = Mock()
    monkeypatch.setattr(agent, 'get_client', groq)
    assert agent.run_agent('Consulta')['provider'] == 'Gemini'
    fake.assert_called_once_with(question='Consulta', system_prompt=agent.AGENT_PROMPT,
                                 max_tool_rounds=agent.MAX_TOOL_ROUNDS)
    groq.assert_not_called()


def test_unknown_provider(monkeypatch):
    monkeypatch.setenv('LLM_PROVIDER', 'unknown')
    with pytest.raises(ValueError, match='Provedor'):
        agent.run_agent('Consulta')
