"""Generate the scenario dashboard from the two frozen sensor inventories."""
import json
from datetime import date, timedelta
from pathlib import Path

from backend.services.coverage_service import SCENARIOS, inventory

TARGET = Path(__file__).parent / "dashboards"
DATASOURCE = {"type": "grafana-postgresql-datasource", "uid": "fiware-postgres"}
CORRIDOR_FILTER = "(${corridor:sqlstring} = 'todos' OR corridor = ${corridor:sqlstring})"


def sql_text(value):
    return "'" + str(value).replace("'", "''") + "'"


def demo_panels(source, sensor_rows, signal_rows, cte):
    def panel(index, title, kind, query, x, y, width, height, **options):
        return {"id": index, "title": title, "type": kind, "datasource": DATASOURCE,
                "gridPos": {"x": x, "y": y, "w": width, "h": height}, "options": options,
                "targets": [{"refId": "A", "datasource": DATASOURCE, "format": "table",
                             "rawQuery": True, "editorMode": "code", "rawSql": query}]}

    points = """WITH points(provider, sensor, corridor, name, neighborhood, lon, lat) AS (VALUES
    """ + ",\n".join(sensor_rows) + """
    ) SELECT sensor, name AS corredor, neighborhood AS bairro, lon::double precision AS longitude,
             lat::double precision AS latitude FROM points WHERE provider = ${scenario:sqlstring}
    """ + "AND " + CORRIDOR_FILTER
    signals = """WITH points(provider, signal, lon, lat) AS (VALUES
    """ + ",\n".join(signal_rows) + """
    ) SELECT signal, lon::double precision AS longitude, lat::double precision AS latitude
        FROM points WHERE provider = ${scenario:sqlstring}"""
    map_panel = panel(101, "Sensores e semáforos simulados", "geomap", points, 0, 5, 15, 12,
                      view={"id": "fit", "allLayers": True}, tooltip={"mode": "details"},
                      controls={"showZoom": True, "showAttribution": True},
                      basemap={"type": "default", "name": "Mapa base", "config": {}},
                      layers=[{"type": "markers", "name": name, "location": {"mode": "auto"},
                               "filterData": {"id": "byRefId", "options": ref}, "tooltip": True,
                               "config": {"style": {"color": {"fixed": color}, "size": {"fixed": 7},
                                                    "opacity": 0.85}}}
                              for ref, name, color in (("A", "Sensores", "blue"), ("B", "Semáforos", "orange"))])
    map_panel["targets"].append({**map_panel["targets"][0], "refId": "B", "rawSql": signals})
    latest = panel(102, "Último instante persistido no período", "table", cte + """
        SELECT corridor_name AS "Corredor", count(*) AS "Amostras", round(avg(speed)::numeric, 1) AS "km/h",
               to_char(max(observed) AT TIME ZONE 'America/Fortaleza', 'DD/MM HH24:MI') AS "Horário local"
        FROM readings WHERE observed = (SELECT max(observed) FROM readings)
        GROUP BY corridor_name ORDER BY corridor_name""", 15, 5, 9, 12)
    for item in source["panels"][4:]:
        item["gridPos"]["y"] += 12
    bottom = max(item["gridPos"]["y"] + item["gridPos"]["h"] for item in source["panels"])
    hourly = panel(103, "Perfil por hora em Fortaleza", "table", cte + """
        SELECT extract(hour FROM observed AT TIME ZONE 'America/Fortaleza') AS hora,
               count(*) AS amostras, round(avg(speed)::numeric, 1) AS velocidade_kmh,
               round((100 * avg(congestion::int))::numeric, 1) AS congestionamento_pct
        FROM readings GROUP BY 1 ORDER BY 1""", 0, bottom, 12, 9)
    weekday = panel(104, "Dias úteis e fim de semana", "table", cte + """
        SELECT CASE WHEN extract(isodow FROM observed AT TIME ZONE 'America/Fortaleza') < 6
                    THEN 'Dias úteis' ELSE 'Fim de semana' END AS periodo,
               count(*) AS amostras, round(avg(speed)::numeric, 1) AS velocidade_kmh,
               round((100 * avg(congestion::int))::numeric, 1) AS congestionamento_pct
        FROM readings GROUP BY 1 ORDER BY 1""", 12, bottom, 12, 9)
    evidence = json.loads((TARGET.parents[1] / "historical_route_demo.json").read_text(encoding="utf-8"))
    rows = ["| Alternativa | Distância (m) | Tempo com tráfego (s) |",
            "| --- | ---: | ---: |"]
    for key, label in (("shortest", "Menor distância"), ("reference", "Referência"), ("dynamic", "Dinâmica")):
        route = evidence["routes"][key]
        rows.append(f"| {label} | {route['distance_m']:.2f} | {route['dynamic_time_s']:.2f} |")
    route_panel = {"id": 105, "title": "Comparação de rotas do cenário piloto", "type": "text",
                   "gridPos": {"x": 0, "y": bottom + 9, "w": 24, "h": 8},
                   "options": {"mode": "markdown", "content":
                       f"Resultado histórico de {evidence['observed_at_local']}. Dados sintéticos. "
                       f"A rota dinâmica economizou **{evidence['time_saved_s']:.2f} s** frente à referência.\n\n"
                       + "\n".join(rows)}}
    workbench = {"id": 106, "title": "Rotas, assistente e diagnóstico", "type": "natal-workbench-panel",
                 "gridPos": {"x": 0, "y": bottom + 17, "w": 24, "h": 24}, "options": {}}
    return [*source["panels"][:4], map_panel, latest, *source["panels"][4:], hourly, weekday, route_panel, workbench]


def scenario_links(uid):
    links = []
    for title, _, provider, start, through in SCENARIOS.values():
        end = date.fromisoformat(through) + timedelta(days=1)
        links.append({"title": title, "type": "link", "icon": "dashboard", "targetBlank": False,
                      "url": f"/d/{uid}?var-scenario={provider}&from={start}T03:00:00.000Z&to={end}T03:00:00.000Z"})
    return links


def generate():
    rows = []
    sensor_rows = []
    signal_rows = []
    corridor_labels = {}
    for _, path, provider, start, end in SCENARIOS.values():
        data = inventory(path)
        for segment in data["segments"]:
            corridor_labels[segment["corridor"]] = segment["name"]
            rows.append("(" + ",".join(map(sql_text, (provider, segment["sensor_id"], segment["corridor"],
                                                      segment["name"], start, end))) + ")")
            sensor_rows.append("(" + ",".join(map(sql_text, (provider, segment["sensor_id"], segment["corridor"], segment["name"],
                segment.get("neighborhood", ""), *segment["sensor_location"]))) + ")")
        for signal in data["signals"]:
            signal_rows.append("(" + ",".join(map(sql_text, (provider, signal["id"], *signal["location"]))) + ")")
    cte = """
        WITH inventory(provider, sensor, corridor, corridor_name, valid_from, valid_through) AS (VALUES
        """ + ",\n".join(rows) + """
        ), readings AS (
            SELECT f.dateobserved::timestamptz AS observed, i.corridor_name,
                   NULLIF(f.averagevehiclespeed,'')::double precision AS speed,
                   NULLIF(f.occupancy,'')::double precision * 100 AS occupancy_pct,
                   NULLIF(f.intensity,'')::double precision AS intensity,
                   NULLIF(f.congested,'')::boolean AS congestion
            FROM transito.trafficflowobserved AS f
            JOIN inventory i ON f.dataprovider = i.provider
                 AND f.entityid IN (i.sensor, 'urn:ngsi-ld:TrafficFlowObserved:' || i.sensor)
            WHERE i.provider = ${scenario:sqlstring}
              AND """ + CORRIDOR_FILTER.replace(" corridor =", " i.corridor =") + """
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
        *(f"SELECT date_trunc('hour', observed) AS time, {metric} AS value FROM readings GROUP BY 1 ORDER BY 1"
          for metric in ("avg(speed)", "avg(occupancy_pct)", "100.0 * avg(congestion::int)", "avg(intensity)")),
        'SELECT corridor_name AS "Corredor", count(*) AS "Amostras", round(avg(speed)::numeric, 1) AS "Velocidade (km/h)", '
        'round((100.0 * avg(congestion::int))::numeric, 1) AS "Congestionamento (%)" '
        "FROM readings GROUP BY corridor_name ORDER BY 4 DESC",
    )
    for panel, query in zip(source["panels"], queries, strict=True):
        if panel["targets"]:
            panel["targets"][0]["rawSql"] = cte + query
        panel["title"] = panel["title"].replace("dos cinco corredores", "por corredor")
    titles = ("Amostras", "Velocidade média", "Ocupação média", "Congestionamento",
              "Velocidade ao longo do tempo", "Ocupação ao longo do tempo",
              "Congestionamento ao longo do tempo", "Intensidade ao longo do tempo", "Resumo por corredor")
    for index, (item, title) in enumerate(zip(source["panels"], titles, strict=True)):
        item["title"] = title
        if index < 4:
            item["gridPos"]["h"] = 5
            item["options"]["graphMode"] = "none"
        if item["type"] == "timeseries":
            item["options"]["legend"]["showLegend"] = False
    first, through = SCENARIOS["zona-sul-v1"][3:]
    end = date.fromisoformat(through) + timedelta(days=1)
    source.update({"uid": "natal-scenarios", "title": "Natal Smart Traffic — cenários sintéticos", "id": None,
                   "time": {"from": f"{first}T03:00:00.000Z", "to": f"{end}T03:00:00.000Z"},
                   "links": scenario_links("natal-scenarios"),
                   "templating": {"list": [{"name": "scenario", "label": "Cenário", "type": "custom", "hide": 2,
                                            "query": "Piloto : simulador-sprint1,Zona Sul : simulador-zona-sul-v1",
                                            "current": {"text": "Zona Sul", "value": "simulador-zona-sul-v1"}}]}})
    source["templating"]["list"].append({"name": "corridor", "label": "Corredor", "type": "custom",
        "query": "Todos : todos," + ",".join(f"{label} : {key}" for key, label in sorted(corridor_labels.items())),
        "current": {"text": "Todos", "value": "todos"}})
    (TARGET / "cenarios.json").write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    source.update({"uid": "natal-reposicao", "title": "Natal Smart Traffic — reposição (dados sintéticos)",
                   "links": scenario_links("natal-reposicao"),
                   "panels": demo_panels(source, sensor_rows, signal_rows, cte)})
    (TARGET / "reposicao.json").write_text(json.dumps(source, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    generate()
