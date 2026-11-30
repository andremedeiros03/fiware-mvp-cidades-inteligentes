
"""Agente Gemini com Tool Calling nativo."""

import os

from google import genai
from google.genai import types

from backend.services.tools_service import (
    TOOLS,
    execute_tool,
)


DEFAULT_MODEL = "gemini-3.5-flash-lite"


def get_gemini_model():

    return os.getenv(
        "GEMINI_MODEL",
        DEFAULT_MODEL
    )


def get_gemini_client():

    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY nao configurada."
        )

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(
            timeout=60000
        )
    )


def build_gemini_tools():
    """Adapta o registro de ferramentas ao Gemini."""

    declarations = []

    for tool in TOOLS:

        function = tool["function"]
        schema = function["parameters"]

        properties = {}

        for name, field in schema.get(
            "properties", {}
        ).items():

            properties[name] = {
                key: value
                for key, value in field.items()
                if key not in ("title", "default")
            }

        parameters = {
            "type": "object",
            "properties": properties,
        }

        if schema.get("required"):
            parameters["required"] = schema["required"]

        kwargs = {
            "name": function["name"],
            "description": function["description"],
        }

        if properties:
            kwargs["parameters_json_schema"] = parameters

        declarations.append(
            types.FunctionDeclaration(**kwargs)
        )

    return [
        types.Tool(
            function_declarations=declarations
        )
    ]


def run_gemini_agent(
    question,
    system_prompt,
    max_tool_rounds=5
):
    """Executa o agente usando a API nativa do Gemini."""

    if not question.strip():
        raise ValueError("Pergunta vazia.")

    if len(question) > 4000:
        raise ValueError("Pergunta muito longa.")

    client = get_gemini_client()
    model = get_gemini_model()

    tools = build_gemini_tools()

    contents = [
        types.Content(
            role="user",
            parts=[
                types.Part.from_text(
                    text=question
                )
            ]
        )
    ]

    tool_history = []

    total_usage = {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "thought_tokens": 0,
    }

    try:

        for iteration in range(max_tool_rounds + 1):

            config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                tools=tools,
                temperature=0.1,
                max_output_tokens=2048,

                automatic_function_calling=(
                    types.AutomaticFunctionCallingConfig(
                        disable=True
                    )
                ),

                tool_config=types.ToolConfig(
                    function_calling_config=(
                        types.FunctionCallingConfig(
                            mode=(
                                "NONE"
                                if iteration == max_tool_rounds
                                else "AUTO"
                            )
                        )
                    )
                )
            )

            response = client.models.generate_content(
                model=model,
                contents=contents,
                config=config
            )

            usage = response.usage_metadata

            if usage:

                thoughts = (
                    usage.thoughts_token_count or 0
                )

                total_usage["prompt_tokens"] += (
                    usage.prompt_token_count or 0
                )

                total_usage["completion_tokens"] += (
                    (usage.candidates_token_count or 0)
                    + thoughts
                )

                total_usage["thought_tokens"] += thoughts

                total_usage["total_tokens"] += (
                    usage.total_token_count or 0
                )

            if not response.candidates:
                raise RuntimeError(
                    "Gemini nao retornou candidatos."
                )

            candidate = response.candidates[0]
            content = candidate.content

            if not content or not content.parts:
                raise RuntimeError(
                    "Gemini retornou conteudo vazio."
                )

            function_calls = [
                part.function_call
                for part in content.parts
                if part.function_call is not None
            ]

            if not function_calls:

                answer = "\n".join(
                    part.text
                    for part in content.parts
                    if part.text and not part.thought
                ).strip()

                if not answer:
                    raise RuntimeError(
                        "Gemini nao retornou resposta textual."
                    )

                finish_reason = getattr(
                    candidate.finish_reason,
                    "value",
                    candidate.finish_reason
                )

                finish_reason = str(
                    finish_reason
                ).lower()

                if finish_reason == "max_tokens":
                    finish_reason = "length"

                return {
                    "provider": "Gemini",
                    "model": response.model_version or model,
                    "question": question,
                    "answer": answer,
                    "synthetic_data": True,
                    "finish_reason": finish_reason,

                    "tool_calls_count": len(
                        tool_history
                    ),

                    "successful_tool_calls": sum(
                        item["result"]["ok"]
                        for item in tool_history
                    ),

                    "tools_used": list(dict.fromkeys(
                        item["name"]
                        for item in tool_history
                    )),

                    "tool_history": tool_history,
                    "usage": total_usage,
                }

            if iteration == max_tool_rounds:
                raise RuntimeError(
                    "Limite de ferramentas atingido."
                )

            # Preserva a resposta original do Gemini,
            # incluindo as thought signatures.
            contents.append(content)

            function_responses = []

            for call in function_calls:

                name = call.name
                arguments = dict(call.args or {})

                # Reutiliza a validacao e a lista de
                # ferramentas autorizadas do projeto.
                result = execute_tool(
                    name,
                    arguments
                )

                tool_history.append({
                    "name": name,
                    "arguments": arguments,
                    "result": result,
                })

                function_response = types.FunctionResponse(
                    id=call.id,
                    name=name,
                    response=result
                )

                function_responses.append(
                    types.Part(
                        function_response=function_response
                    )
                )

            contents.append(
                types.Content(
                    role="user",
                    parts=function_responses
                )
            )

        raise RuntimeError(
            "Gemini nao concluiu a solicitacao."
        )

    finally:
        client.close()
