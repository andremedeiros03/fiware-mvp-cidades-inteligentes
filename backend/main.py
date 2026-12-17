
import logging

import networkx as nx
import requests
import groq
import httpx
import httpx2
from google.genai import errors as gemini_errors

from backend.schemas.agent import AgentRequest

from backend.services.agent_service import (
    run_agent,
)

from fastapi import FastAPI, HTTPException, Query, Depends
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from backend.config import BASE_DIR, ACTIVE_GEODATA_DIR, ACTIVE_SEGMENTS_PATH, EXPANSION_DIR
from backend.services.coverage_service import SCENARIOS, coverage, scenario_catalog, scenario_period_valid, segment_jurisdictions
from backend.services.security_service import router as security_router, require_permission

from backend.schemas.routing import RouteRequest

from backend.services.history_service import (
    get_traffic_summary,
    get_segment_metadata,
    parse_timestamp,
)

from backend.services.orion_service import (
    get_current_traffic,
)

from backend.services.analytics_service import (
    analyze_current_traffic,
    analyze_historical_traffic,
)

from backend.services.temporal_service import (
    parse_period,
    analyze_hourly_traffic,
    analyze_daily_traffic,
    find_best_travel_period,
    compare_weekday_weekend,
    select_sensors,
)

from backend.services.routing_service import (
    compare_routes,
)


logger = logging.getLogger(__name__)


app = FastAPI(
    title="Natal Smart Traffic API",
    description=(
        "API de mobilidade urbana inteligente "
        "integrada ao ecossistema FIWARE, "
        "com analise historica de trafego e "
        "recomendacao dinamica de rotas. "
        "Todos os dados de trafego sao sinteticos."
    ),
    version="0.4.0",
    contact={
        "name": "Projeto academico - UFRN / IMD"
    }
)


app.include_router(security_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)

def execute_service(function, *args):
    """Executa um servico e trata falhas de infraestrutura."""

    try:
        return function(*args)

    except requests.Timeout as error:
        logger.exception("Timeout no servico externo")

        raise HTTPException(
            status_code=504,
            detail="Tempo limite do servico externo excedido."
        ) from error

    except requests.RequestException as error:
        logger.exception("Falha de comunicacao externa")

        raise HTTPException(
            status_code=503,
            detail="Fonte de dados temporariamente indisponivel."
        ) from error

    except nx.NetworkXNoPath as error:
        raise HTTPException(
            status_code=404,
            detail="Nao existe caminho entre os pontos."
        ) from error

    except (RuntimeError, FileNotFoundError) as error:
        logger.exception("Servico indisponivel")

        raise HTTPException(
            status_code=503,
            detail="Servico temporariamente indisponivel."
        ) from error

    except ValueError as error:

        message = str(error)

        if message.startswith((
            "Coordenada",
            "Origem e destino"
        )):
            raise HTTPException(
                status_code=422,
                detail=message
            ) from error

        logger.exception("Dados internos inconsistentes")

        raise HTTPException(
            status_code=503,
            detail="Dados internos inconsistentes."
        ) from error


def validate_period(start, end):
    """Valida o intervalo temporal solicitado."""

    try:
        start_ms = parse_timestamp(start)
        end_ms = parse_timestamp(end)

        if end_ms <= start_ms:
            raise ValueError(
                "A data final deve ser posterior a inicial."
            )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error


@app.get("/", tags=["Sistema"])
def root():

    return {
        "name": "Natal Smart Traffic API",
        "version": app.version,
        "synthetic_data": True,
        "documentation": "/docs",
    }


@app.get("/health", tags=["Sistema"])
def health():

    return {
        "status": "ok",
        "inventory_version": "zona-sul-v1" if ACTIVE_GEODATA_DIR == EXPANSION_DIR else "piloto-v1",
        "service": "natal-smart-traffic",
        "version": app.version,
        "synthetic_data": True,
    }


@app.get("/traffic/current", tags=["Trafego"], dependencies=[Depends(require_permission)])
def current_traffic(view: str = Query("snapshot", pattern="^(snapshot|segments|corridors|signals|coverage|scenarios|jurisdictions)$")):

    # The same traffic permission applies to the geographic inventory and live snapshot.
    if view == "coverage":
        return execute_service(lambda: coverage(ACTIVE_SEGMENTS_PATH.stat().st_mtime_ns))
    if view == "scenarios":
        return execute_service(scenario_catalog)
    if view == "jurisdictions":
        return execute_service(segment_jurisdictions)
    if view != "snapshot":
        path = {
            "segments": ACTIVE_SEGMENTS_PATH,
            "corridors": ACTIVE_GEODATA_DIR / "monitored_roads.geojson",
            "signals": ACTIVE_GEODATA_DIR / "signals.geojson",
        }[view]
        if not path.is_file():
            raise HTTPException(503, "Inventario geografico indisponivel.")
        return FileResponse(path, media_type="application/json", headers={"Cache-Control": "no-store"})

    result = execute_service(
        get_current_traffic
    )

    if not result["ok"]:
        raise HTTPException(
            status_code=503,
            detail="Consulta incompleta ao Orion-LD."
        )

    return result


@app.get("/traffic/history", tags=["Trafego"], dependencies=[Depends(require_permission)])
def traffic_history(

    start: str = Query(
        ...,
        description="Inicio ISO 8601 com fuso horario"
    ),

    end: str = Query(
        ...,
        description="Fim exclusivo ISO 8601 com fuso horario"
    )

):

    validate_period(start, end)

    return execute_service(
        get_traffic_summary,
        start,
        end
    )


@app.get("/analytics/current", tags=["Analises"], dependencies=[Depends(require_permission)])
def current_analytics(corridor: str | None = None, neighborhood: str | None = None):

    result = execute_service(
        analyze_current_traffic if corridor is None and neighborhood is None else
        lambda: analyze_current_traffic(corridor, neighborhood)
    )

    if not result["ok"]:
        raise HTTPException(
            status_code=503,
            detail="Dados de trafego incompletos."
        )

    return result


@app.get("/analytics/history", tags=["Analises"], dependencies=[Depends(require_permission)])
def historical_analytics(

    start: str = Query(
        ...,
        description="Inicio ISO 8601 com fuso horario"
    ),

    end: str = Query(
        ...,
        description="Fim exclusivo ISO 8601 com fuso horario"
    )

):

    validate_period(start, end)

    return execute_service(
        analyze_historical_traffic,
        start,
        end
    )


def execute_temporal(function, start, end, corridor=None, *, full_days=False, scenario=None, neighborhood=None):
    """Valida parametros do cliente sem mascarar falhas internas."""
    try:
        start_local, end_local = parse_period(start, end)
        if full_days and any((start_local.hour, start_local.minute,
                              end_local.hour, end_local.minute)):
            raise ValueError("Melhores horarios exigem dias completos no horario local.")
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    if scenario is not None or neighborhood is not None:
        if scenario not in (*SCENARIOS, None):
            raise HTTPException(422, "Cenário histórico desconhecido.")
        try:
            select_sensors(corridor, scenario, neighborhood)
        except ValueError as error:
            raise HTTPException(422, "O recorte não possui sensores neste cenário.") from error
        except FileNotFoundError as error:
            raise HTTPException(503, "Inventário do cenário indisponível.") from error
        if scenario is not None and not scenario_period_valid(scenario, start_local, end_local):
            raise HTTPException(422, "Período fora da validade do cenário.")
        return execute_service(lambda: function(start, end, corridor, scenario=scenario, neighborhood=neighborhood))

    if corridor is not None:
        metadata = execute_service(get_segment_metadata)
        if not metadata:
            raise HTTPException(status_code=503, detail="Inventario de sensores indisponivel.")
        if corridor not in {segment["corridor"] for segment in metadata.values()}:
            raise HTTPException(status_code=422, detail="Corredor desconhecido.")

    return execute_service(function, start, end, corridor)


@app.get("/analytics/hourly", tags=["Analises"], dependencies=[Depends(require_permission)])
def hourly_analytics(
    start: str = Query(..., description="Inicio inclusivo ISO 8601 com fuso horario"),
    end: str = Query(..., description="Fim exclusivo ISO 8601 com fuso horario"),
    corridor: str | None = Query(None, description="Identificador do corredor (opcional)"),
    scenario: str | None = None,
    neighborhood: str | None = None,
):
    return execute_temporal(analyze_hourly_traffic, start, end, corridor, scenario=scenario, neighborhood=neighborhood)


@app.get("/analytics/daily", tags=["Analises"], dependencies=[Depends(require_permission)])
def daily_analytics(
    start: str = Query(..., description="Inicio inclusivo ISO 8601 com fuso horario"),
    end: str = Query(..., description="Fim exclusivo ISO 8601 com fuso horario"),
    corridor: str | None = Query(None, description="Identificador do corredor (opcional)"),
    scenario: str | None = None,
    neighborhood: str | None = None,
):
    return execute_temporal(analyze_daily_traffic, start, end, corridor, scenario=scenario, neighborhood=neighborhood)


@app.get("/analytics/best-period", tags=["Analises"], dependencies=[Depends(require_permission)])
def best_period_analytics(
    start: str = Query(..., description="Inicio inclusivo a meia-noite local, ISO 8601"),
    end: str = Query(..., description="Fim exclusivo a meia-noite local, ISO 8601"),
    corridor: str | None = Query(None, description="Identificador do corredor (opcional)"),
    scenario: str | None = None,
    neighborhood: str | None = None,
):
    return execute_temporal(find_best_travel_period, start, end, corridor, full_days=True, scenario=scenario, neighborhood=neighborhood)


@app.get("/analytics/weekday-weekend", tags=["Analises"], dependencies=[Depends(require_permission)])
def weekday_weekend_analytics(
    start: str = Query(..., description="Inicio inclusivo ISO 8601 com fuso horario"),
    end: str = Query(..., description="Fim exclusivo ISO 8601 com fuso horario"),
    corridor: str | None = Query(None, description="Identificador do corredor (opcional)"),
    scenario: str | None = None,
    neighborhood: str | None = None,
):
    return execute_temporal(compare_weekday_weekend, start, end, corridor, scenario=scenario, neighborhood=neighborhood)


@app.post("/routes/compare", tags=["Rotas"], dependencies=[Depends(require_permission)])
def route_comparison(payload: RouteRequest):

    origin = (
        payload.origin.latitude,
        payload.origin.longitude,
    )

    destination = (
        payload.destination.latitude,
        payload.destination.longitude,
    )

    return execute_service(
        compare_routes,
        origin,
        destination
    )


@app.post("/agent/chat", tags=["Inteligencia Artificial"], dependencies=[Depends(require_permission)])
def agent_chat(payload: AgentRequest):

    try:

        result = run_agent(
            payload.question
        )

        return result

    except gemini_errors.APIError as error:
        code = error.code
        logger.warning("Falha na API Gemini: HTTP %s", code)
        status, detail = {
            429: (429, "Limite de utilizacao do Gemini atingido."),
            408: (504, "Tempo limite da IA excedido."),
            504: (504, "Tempo limite da IA excedido."),
            401: (503, "Configuracao da IA indisponivel."),
            403: (503, "Configuracao da IA indisponivel."),
            404: (503, "Modelo da IA indisponivel."),
            503: (503, "Gemini temporariamente indisponivel."),
        }.get(code, (502, "Falha de comunicacao com a IA."))
        raise HTTPException(status_code=status, detail=detail) from error

    except (httpx.TimeoutException, httpx2.TimeoutException, TimeoutError) as error:
        raise HTTPException(
            status_code=504, detail="Tempo limite da IA excedido."
        ) from error

    except (httpx.TransportError, httpx2.TransportError) as error:
        raise HTTPException(
            status_code=502, detail="Falha de comunicacao com a IA."
        ) from error

    except groq.RateLimitError as error:

        raise HTTPException(
            status_code=429,
            detail=(
                "Limite de utilizacao da Groq atingido. "
                "Tente novamente posteriormente."
            )
        ) from error

    except groq.APITimeoutError as error:

        raise HTTPException(
            status_code=504,
            detail="Tempo limite da IA excedido."
        ) from error

    except (
        groq.AuthenticationError,
        groq.PermissionDeniedError
    ) as error:

        raise HTTPException(
            status_code=503,
            detail="Configuracao da IA indisponivel."
        ) from error

    except groq.APIError as error:

        logger.warning(
            "Falha na Groq: %s",
            type(error).__name__
        )

        raise HTTPException(
            status_code=502,
            detail="Falha de comunicacao com a IA."
        ) from error

    except RuntimeError as error:

        logger.exception("Falha durante a execucao do agente")

        raise HTTPException(
            status_code=503,
            detail="Agente temporariamente indisponivel."
        ) from error

    except Exception as error:

        logger.error(
            "Erro no agente: %s",
            type(error).__name__
        )

        raise HTTPException(
            status_code=500,
            detail="Erro interno no agente."
        ) from error


@app.get("/admin/diagnostics", tags=["Seguranca"], dependencies=[Depends(require_permission)])
def admin_diagnostics(identity=Depends(require_permission)):
    """Diagnostico de aplicacao, sem credenciais nem acesso aos bancos."""
    if not any(role["name"] == "traffic_manager" for role in identity["roles"]):
        raise HTTPException(403, "Diagnostico reservado ao gestor de trafego.")
    return {"service": "natal-smart-traffic", "version": app.version,
            "security": "Keyrock PDP", "synthetic_data": True}


@app.get("/demo/historical-route", tags=["Rotas"])
def historical_route_artifact():
    """Serve the existing public academic evidence, with synthetic data only."""
    path = BASE_DIR / "historical_route_demo.json"
    if not path.is_file():
        raise HTTPException(503, "Cenario historico demonstrativo indisponivel.")
    return FileResponse(path, media_type="application/json")
