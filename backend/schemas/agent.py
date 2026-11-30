
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


class AgentRequest(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "question": (
                        "Qual corredor apresenta maior "
                        "congestionamento no ultimo "
                        "cenario simulado?"
                    )
                }
            ]
        }
    )

    question: str = Field(
        min_length=1,
        max_length=4000,
        description="Pergunta para o agente inteligente"
    )

    @field_validator("question")
    @classmethod
    def validate_question(cls, value):

        value = value.strip()

        if not value:
            raise ValueError(
                "A pergunta nao pode estar vazia."
            )

        return value
