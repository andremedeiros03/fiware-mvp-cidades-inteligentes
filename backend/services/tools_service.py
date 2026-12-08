
import logging
from statistics import mean
from time import sleep

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from backend.services.coverage_service import scenario_catalog

from backend.services.analytics_service import (
    analyze_current_traffic,
    analyze_historical_traffic,
    summarize_snapshot,
)

from backend.services.orion_service import (
    get_current_traffic,
)

from backend.services.history_service import (
    parse_timestamp,
    get_latest_complete_snapshot,
)

from backend.services.routing_service import (
    compare_routes,
)

from backend.services.temporal_service import (
    analyze_hourly_traffic,
    analyze_daily_traffic,
    find_best_travel_period,
    compare_weekday_weekend,
)

logger = logging.getLogger(__name__)


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HistoryArgs(EmptyArgs):
    start: str = Field(
        description="Inicio ISO 8601 com fuso horario."
    )
    end: str = Field(
        description="Fim exclusivo ISO 8601 com fuso horario."
    )
    scenario: Literal["piloto-v1", "zona-sul-v1"] | None = Field(
        default=None, description="piloto-v1: 27/11 a 03/12/2026; zona-sul-v1: 10/12 a 16/12/2026."
    )

class TemporalArgs(HistoryArgs):
    corridor: str | None = Field(
        default=None,
        description=(
            "Identificador opcional do corredor no inventário do cenário."
        )
    )

    neighborhood: str | None = Field(default=None, description="Nome do bairro no cenário Zona Sul.")

class RouteArgs(EmptyArgs):
    origin_latitude: float = Field(ge=-90, le=90)
    origin_longitude: float = Field(ge=-180, le=180)
    destination_latitude: float = Field(ge=-90, le=90)
    destination_longitude: float = Field(ge=-180, le=180)



def enrich_analysis(result):
    """Calcula comparacoes antes de enviar os dados a LLM."""

    corridors = result["corridors"]

    def average(values):
        valid = [v for v in values if v is not None]
        return round(mean(valid), 3) if valid else None

    ranked = [
        c for c in corridors
        if c["congestion_pct"] is not None
    ]

    speeds = [
        c for c in corridors
        if c["avg_speed_kph"] is not None
    ]

    # Identifica o maior percentual de congestionamento.
    max_congestion = (
        max(c["congestion_pct"] for c in ranked)
        if ranked else None
    )

    # Preserva todos os corredores empatados.
    leaders = [
        c["corridor"]
        for c in ranked
        if c["congestion_pct"] == max_congestion
    ]

    result["most_congested_corridors"] = (
        leaders
        if max_congestion is not None
        and max_congestion > 0
        else []
    )

    # Mantem compatibilidade com a estrutura anterior.
    result["most_congested_corridor"] = (
        leaders[0]
        if len(leaders) == 1
        and max_congestion is not None
        and max_congestion > 0
        else None
    )

    result["highest_congestion_pct"] = max_congestion

    result["no_congestion_detected"] = (
        bool(corridors)
        and len(ranked) == len(corridors)
        and max_congestion == 0
    )

    # Identifica corredores com menor velocidade.
    min_speed = (
        min(c["avg_speed_kph"] for c in speeds)
        if speeds else None
    )

    lowest_speed_corridors = [
        c["corridor"]
        for c in speeds
        if c["avg_speed_kph"] == min_speed
    ]

    result["lowest_absolute_speed_corridors"] = (
        lowest_speed_corridors
    )

    result["lowest_absolute_speed_corridor"] = (
        lowest_speed_corridors[0]
        if len(lowest_speed_corridors) == 1
        else None
    )

    # Identifica corredores com maior velocidade.
    max_speed = (
        max(c["avg_speed_kph"] for c in speeds)
        if speeds else None
    )

    highest_speed_corridors = [
        c["corridor"]
        for c in speeds
        if c["avg_speed_kph"] == max_speed
    ]

    result["highest_absolute_speed_corridors"] = (
        highest_speed_corridors
    )

    result["highest_absolute_speed_corridor"] = (
        highest_speed_corridors[0]
        if len(highest_speed_corridors) == 1
        else None
    )

    # Compara cada corredor com os demais.
    for corridor in corridors:

        others = [
            c for c in corridors
            if c["corridor"] != corridor["corridor"]
        ]

        corridor["other_corridors_avg_speed_kph"] = (
            average([
                c["avg_speed_kph"] for c in others
            ])
        )

        corridor["other_corridors_avg_occupancy_pct"] = (
            average([
                c["avg_occupancy_pct"] for c in others
            ])
        )

    result["aggregation_method"] = (
        "Media aritmetica dos indicadores dos corredores."
    )

    result["occupancy_definition"] = (
        "Indicador sintetico de ocupacao da via. "
        "Nao representa capacidade utilizada do sensor."
    )

    result["congestion_note"] = (
        "Menor velocidade absoluta nao implica "
        "necessariamente maior congestionamento. "
        "Os corredores possuem velocidades de "
        "referencia diferentes."
    )

    result["ranking_note"] = (
        "Todos os empates sao preservados nas listas. "
        "Os campos singulares retornam null quando "
        "nao existe um unico lider. "
        "Indicadores ausentes nao equivalem a zero."
    )

    return result


    for corridor in corridors:

        others = [
            c for c in corridors
            if c["corridor"] != corridor["corridor"]
        ]

        corridor["other_corridors_avg_speed_kph"] = (
            average([
                c["avg_speed_kph"] for c in others
            ])
        )

        corridor["other_corridors_avg_occupancy_pct"] = (
            average([
                c["avg_occupancy_pct"] for c in others
            ])
        )

    result["aggregation_method"] = (
        "Media aritmetica dos indicadores dos corredores."
    )

    result["occupancy_definition"] = (
        "Indicador sintetico de ocupacao da via. "
        "Nao representa capacidade utilizada do sensor."
    )

    return result


def current_analysis_tool():

    for delay in (0, 0.35, 0.7):
        if delay:
            sleep(delay)
        result = analyze_current_traffic()
        if (result["ok"] and result["synchronized_snapshot"]
                and 0 < result["total_sensors"] == result["expected_sensors"]):
            break
    else:
        if not result["ok"]:
            raise RuntimeError("Consulta incompleta.")

        result = summarize_snapshot(get_latest_complete_snapshot())
        result["analysis_type"] = "historical_snapshot"
        result["fallback_reason"] = "O Orion-LD não forneceu um snapshot completo e sincronizado nas retentativas."

    result["snapshot_timestamp"] = result["observation_timestamps"][0]
    result["available_scenarios"] = scenario_catalog()
    return enrich_analysis(result)


def historical_analysis_tool(start, end, scenario=None):

    duration = (
        parse_timestamp(end) -
        parse_timestamp(start)
    )

    if duration <= 0:
        raise ValueError("Periodo invalido.")

    if duration > 31 * 24 * 60 * 60 * 1000:
        raise ValueError("Limite de 31 dias por consulta.")

    if scenario is not None:
        return analyze_daily_traffic(start, end, scenario=scenario)

    result = analyze_historical_traffic(start, end)

    result["coverage_note"] = (
        "Os indicadores consideram as observacoes "
        "disponiveis no intervalo solicitado. "
        "A ausencia de uma verificacao de cobertura "
        "nao significa que existam dados faltantes. "
        "Nao afirme cobertura completa ou incompleta "
        "sem evidencia especifica."
    )

    return enrich_analysis(result)


def current_traffic_tool():

    result = get_current_traffic()

    if not result["ok"]:
        raise RuntimeError("Consulta incompleta.")

    return result


def route_comparison_tool(
    origin_latitude,
    origin_longitude,
    destination_latitude,
    destination_longitude,
):

    result = compare_routes(
        (origin_latitude, origin_longitude),
        (destination_latitude, destination_longitude)
    )

    # A geometria completa permanece disponivel
    # no endpoint /routes/compare.
    # A LLM recebe apenas os indicadores relevantes.

    for route in result["routes"].values():

        route["total_route_edges"] = len(
            route["geojson"]["features"]
        )

        route.pop("geojson", None)
        route.pop("nodes", None)

    result["coverage_note"] = (
        "total_edges representa o grafo inteiro. "
        "total_route_edges representa as arestas do trajeto. "
        "monitored_distance_pct representa a porcentagem "
        "da distancia do trajeto coberta pelos sensores. "
        "As arestas nao monitoradas utilizam velocidades "
        "de referencia."
    )

    best_time = min(
        route["dynamic_time_s"]
        for route in result["routes"].values()
    )

    result["fastest_route_options"] = [
        name
        for name, route in result["routes"].items()
        if route["dynamic_time_s"] == best_time
    ]

    result["has_time_advantage"] = (
        result["time_saved_s"] > 0
    )

    return result



REGISTRY = {
    "analyze_current_traffic": (
        EmptyArgs,
        current_analysis_tool,
        "Analisa congestionamento, velocidade e ocupacao "
        "dos corredores no ultimo cenario simulado."
    ),

    "analyze_historical_traffic": (
        HistoryArgs,
        historical_analysis_tool,
        "Analisa dados historicos do CrateDB em um periodo. "
        "Utilize UTC-03:00 para horarios locais de Natal. Informe o cenário quando solicitado."
    ),

    "get_current_traffic": (
        EmptyArgs,
        current_traffic_tool,
        "Consulta observacoes detalhadas dos sensores ativos "
        "e respectivos segmentos e bairros monitorados."
    ),

    "compare_routes": (
        RouteArgs,
        route_comparison_tool,
        "Compara rotas por distancia, tempo de referencia "
        "e tempo dinamico. Exige coordenadas de origem "
        "e destino fornecidas pelo usuario."
    ),

    "analyze_hourly_traffic": (
        TemporalArgs,
        analyze_hourly_traffic,
        "Analisa o trafego sintetico agrupado por hora "
        "local de Natal. Identifica congestionamento, "
        "velocidade, ocupacao e cobertura por horario. "
        "Permite filtrar um corredor."
    ),

    "analyze_daily_traffic": (
        TemporalArgs,
        analyze_daily_traffic,
        "Compara indicadores diarios do trafego sintetico "
        "e informa a cobertura de cada dia."
    ),

    "find_best_travel_period": (
        TemporalArgs,
        find_best_travel_period,
        "Identifica os melhores e piores horarios "
        "historicos segundo o congestionamento. "
        "Exige inicio e fim alinhados a meia-noite "
        "no horario de Natal. Preserva empates e exclui "
        "horarios com cobertura incompleta. "
        "Nao representa previsao de trafego real."
    ),

    "compare_weekday_weekend": (
        TemporalArgs,
        compare_weekday_weekend,
        "Compara congestionamento, velocidade e ocupacao "
        "entre dias uteis e finais de semana no periodo "
        "historico simulado."
    ),
}



TOOLS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": schema.model_json_schema()
        }
    }
    for name, (schema, function, description)
    in REGISTRY.items()
]



def add_local_snapshot_times(data):
    """Acrescenta horarios locais sem alterar os timestamps originais."""
    from datetime import datetime, timedelta, timezone

    if not isinstance(data, dict) or "observation_timestamps" not in data:
        return data

    local_tz = timezone(timedelta(hours=-3))

    def convert(value):
        if value is None:
            return None
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            raise RuntimeError("Timestamp de observacao sem fuso horario.")
        return dt.astimezone(local_tz).isoformat()

    result = dict(data)
    result["observation_timestamps_local"] = [
        convert(value) for value in data["observation_timestamps"]
    ]
    if isinstance(data.get("observations"), list):
        result["observations"] = [
            {**obs, "observed_at_local": convert(obs.get("observed_at"))}
            for obs in data["observations"]
        ]
    return result


def execute_tool(name, arguments):
    """Executa somente ferramentas autorizadas."""

    if name not in REGISTRY:
        return {
            "ok": False,
            "error": "Ferramenta nao autorizada."
        }

    schema, function, _ = REGISTRY[name]

    try:

        validated = schema.model_validate(arguments)

        data = add_local_snapshot_times(function(**validated.model_dump(exclude_unset=True)))

        return {
            "ok": True,
            "data": data
        }

    except ValueError:

        return {
            "ok": False,
            "error": (
                "Parametros invalidos. Verifique "
                "coordenadas ou intervalo temporal."
            )
        }

    except Exception:

        logger.exception("Falha na ferramenta %s", name)

        return {
            "ok": False,
            "error": "Nao foi possivel consultar o servico."
        }
