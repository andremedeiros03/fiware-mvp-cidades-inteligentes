"""Generate the scenario dashboard from the two frozen sensor inventories."""
import json
from datetime import date, timedelta
from pathlib import Path

from backend.services.coverage_service import SCENARIOS, inventory

TARGET = Path(__file__).parent / "dashboards"


def sql_text(value):
    return "'" + str(value).replace("'", "''") + "'"


def generate():
    rows = []
    for _, path, provider, start, end in SCENARIOS.values():
        for segment in inventory(path)["segments"]:
            rows.append("(" + ",".join(map(sql_text, (provider, segment["sensor_id"], segment["corridor"], start, end))) + ")")
    cte = """
        WITH inventory(provider, sensor, corridor, valid_from, valid_through) AS (VALUES
        """ + ",\n".join(rows) + """
        ), readings AS (
            SELECT f.dateobserved::timestamptz AS observed, i.corridor,
                   NULLIF(f.averagevehiclespeed,'')::double precision AS speed,
                   NULLIF(f.occupancy,'')::double precision * 100 AS occupancy_pct,
                   NULLIF(f.intensity,'')::double precision AS intensity,
                   NULLIF(f.congested,'')::boolean AS congestion
            FROM transito.trafficflowobserved AS f
            JOIN inventory i ON f.dataprovider = i.provider
                 AND f.entityid IN (i.sensor, 'urn:ngsi-ld:TrafficFlowObserved:' || i.sensor)
            WHERE i.provider = ${scenario:sqlstring}
              AND (f.dateobserved::timestamptz AT TIME ZONE 'America/Fortaleza')::date
                  BETWEEN i.valid_from::date AND i.valid_through::date
              AND $__timeFilter(f.dateobserved::timestamptz)
        )
    """
    source = json.loads((TARGET / "salgado-filho.json").read_text(encoding="utf-8"))
    queries = (
        "SELECT count(*) AS total FROM readings",
        "SELECT avg(speed) AS velocidade FROM readings",
        "SELECT avg(occupancy_pct) AS ocupacao FROM readings",
        "SELECT 100.0 * avg(congestion::int) AS congestionamento FROM readings",
        *(f"SELECT date_trunc('hour', observed) AS time, corridor AS metric, {metric} AS value FROM readings GROUP BY 1,2 ORDER BY 1,2"
          for metric in ("avg(speed)", "avg(occupancy_pct)", "100.0 * avg(congestion::int)", "avg(intensity)")),
        "SELECT corridor, count(*) AS amostras, avg(speed) AS velocidade, 100.0 * avg(congestion::int) AS congestionamento "
        "FROM readings GROUP BY corridor ORDER BY 4 DESC",
    )
    for panel, query in zip(source["panels"], queries, strict=True):
        if panel["targets"]:
            panel["targets"][0]["rawSql"] = cte + query
        panel["title"] = panel["title"].replace("dos cinco corredores", "por corredor")
    first = min(item[3] for item in SCENARIOS.values())
    end = date.fromisoformat(max(item[4] for item in SCENARIOS.values())) + timedelta(days=1)
    source.update({"uid": "natal-scenarios", "title": "Natal Smart Traffic — cenários sintéticos", "id": None,
                   "time": {"from": f"{first}T03:00:00.000Z", "to": f"{end}T03:00:00.000Z"},
                   "templating": {"list": [{"name": "scenario", "label": "Cenário", "type": "custom",
                                            "query": "Piloto : simulador-sprint1,Zona Sul : simulador-zona-sul-v1",
                                            "current": {"text": "Zona Sul", "value": "simulador-zona-sul-v1"}}]}})
    (TARGET / "cenarios.json").write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    generate()
