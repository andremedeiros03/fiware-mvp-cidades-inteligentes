
import json
import requests

from backend.config import (
    ORION_URL,
    FIWARE_TENANT,
    REQUEST_TIMEOUT,
    ACTIVE_SEGMENTS_PATH,
)

TRANSPORT = (
    "https://smartdatamodels.org/"
    "dataModel.Transportation/"
)

SDM = "https://smartdatamodels.org/"

HEADERS = {
    "NGSILD-Tenant": FIWARE_TENANT,
    "Accept": "application/json",
}


def get_entity(entity_id):
    """Consulta uma entidade NGSI-LD no Orion."""

    response = requests.get(
        f"{ORION_URL}/ngsi-ld/v1/entities/{entity_id}",
        headers=HEADERS,
        timeout=REQUEST_TIMEOUT,
    )

    response.raise_for_status()

    return response.json()


def get_property(entity, attribute):
    """Extrai o valor de uma propriedade NGSI-LD."""

    return entity.get(attribute, {}).get("value")


def normalize_traffic(entity, segment):
    """Padroniza uma observação de tráfego."""

    relationship = entity.get(
        f"{TRANSPORT}refRoadSegment", {}
    ).get("object")

    expected = (
        f"urn:ngsi-ld:RoadSegment:{segment['id']}"
    )

    if relationship != expected:
        raise ValueError(
            f"Segmento inconsistente: {entity['id']}"
        )

    return {
        "sensor_id": entity["id"],
        "segment_id": segment["id"],
        "ref_road_segment": relationship,
        "corridor": segment["corridor"],
        "road_name": segment["name"],
        "neighborhood": segment.get("neighborhood"),
        "edge": segment["edge"],
        "length_m": segment["length_m"],
        "reference_speed_kph": segment[
            "reference_speed_kph"
        ],
        "speed_kph": get_property(
            entity,
            f"{TRANSPORT}averageVehicleSpeed"
        ),
        "occupancy": get_property(
            entity,
            f"{TRANSPORT}occupancy"
        ),
        "intensity": get_property(
            entity,
            f"{TRANSPORT}intensity"
        ),
        "congested": get_property(
            entity,
            f"{TRANSPORT}congested"
        ),
        "observed_at": get_property(
            entity,
            f"{SDM}dateObserved"
        ),
        "data_provider": get_property(
            entity,
            f"{SDM}dataProvider"
        ),
        "location": get_property(
            entity,
            "location"
        ),
    }


def get_current_traffic():
    """Consulta os sensores do inventario geografico."""

    with ACTIVE_SEGMENTS_PATH.open(
        encoding="utf-8"
    ) as file:
        inventory = json.load(file)

    observations = []
    errors = []

    for segment in inventory["segments"]:

        entity_id = (
            "urn:ngsi-ld:TrafficFlowObserved:"
            + segment["sensor_id"]
        )

        try:
            entity = get_entity(entity_id)

            observation = normalize_traffic(
                entity,
                segment
            )

            observations.append(observation)

        except (
            requests.RequestException,
            ValueError,
            KeyError
        ) as error:
            errors.append({
                "sensor_id": entity_id,
                "error": str(error)
            })

    congested = [
        obs for obs in observations
        if obs["congested"] is True
    ]

    timestamps = sorted({
        obs["observed_at"]
        for obs in observations
        if obs["observed_at"]
    })

    return {
        "source": "Orion-LD",
        "synthetic_data": True,
        "inventory_version": inventory.get("version", "piloto-v1"),
        "expected_sensors": len(
            inventory["segments"]
        ),
        "total_sensors": len(observations),
        "congested_segments": len(congested),
        "observation_timestamps": timestamps,
        "errors": errors,
        "ok": not errors,
        "observations": observations
    }


if __name__ == "__main__":
    result = get_current_traffic()

    print(json.dumps(
        result,
        indent=2,
        ensure_ascii=True
    ))
