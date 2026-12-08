"""Ensaio acadêmico de uma observação isolada, sem gravar no cenário oficial."""
import argparse
from datetime import datetime, timezone
import json
from re import fullmatch
import subprocess
import time
from uuid import uuid4

from sprint1.common import API_KEY, CRATE, IOTA, IOTA_HEADERS, ORION, OUT, TENANT, load_inventory, observation_id, request
from sprint1.expand_simulation import connect
from sprint1.provision import iota_device

PROVIDER = "demo-banca-sprint4"
RECEIPT = OUT / "zona-sul-v1" / "banca-ultima-observacao.json"
VERIFIED = OUT / "zona-sul-v1" / "banca-prova-verificada.json"
PAYLOAD = {"v": 32, "q": 21, "o": 0.18}
ATTRS = "https://smartdatamodels.org/dataModel.Transportation/"
SDM = "https://smartdatamodels.org/"


def inspect(receipt):
    entity = receipt["entity"]
    if not fullmatch(r"urn:ngsi-ld:TrafficFlowObserved:banca-s4-[a-f0-9]{12}", entity):
        raise ValueError("Recibo fora do namespace de demonstração.")
    instant = datetime.fromisoformat(receipt["dateObserved"].replace("Z", "+00:00"))
    _, row = request("GET", f"{ORION}/ngsi-ld/v1/entities/{entity}", headers={"NGSILD-Tenant": TENANT}, accept=(200, 404))
    orion = isinstance(row, dict) and row.get(SDM + "dataProvider", {}).get("value") == PROVIDER and all(
        float(row.get(ATTRS + key, {}).get("value", -1)) == value
        for key, value in (("averageVehicleSpeed", 32), ("intensity", 21), ("occupancy", 0.18))
    ) and datetime.fromisoformat(row[SDM + "dateObserved"]["value"].replace("Z", "+00:00")) == instant
    _, query = request("POST", f"{CRATE}/_sql", {"stmt":
        "SELECT averagevehiclespeed, intensity, occupancy FROM mttransito.ettrafficflowobserved "
        "WHERE entity_id=? AND dateobserved=? AND dataprovider=?",
        "args": [entity, int(instant.timestamp() * 1000), PROVIDER]})
    # The entity and instant are validated before constructing this read-only query.
    sql = ("SELECT averagevehiclespeed, intensity, occupancy FROM transito.trafficflowobserved "
           f"WHERE entityid IN ('{entity}','{entity.rsplit(':', 1)[-1]}') AND dataprovider='{PROVIDER}' "
           f"AND dateobserved::timestamptz = '{instant.isoformat()}'::timestamptz;")
    result = subprocess.run(["docker", "exec", "postgres-db", "psql", "-XAt", "-v", "ON_ERROR_STOP=1",
                             "-U", "draco_user", "-d", "fiware_data", "-c", sql],
                            check=True, capture_output=True, text=True, timeout=12)
    crate = [list(map(float, record)) for record in query["rows"]]
    postgres = [list(map(float, record.split("|"))) for record in result.stdout.splitlines()]
    return {"orion": bool(orion), "cratedb_linhas": len(crate), "postgresql_linhas": len(postgres),
            "valores_coincidem": crate == postgres == [[32, 21, 0.18]]}


def publish():
    asset = load_inventory(OUT / "zona-sul-v1")["segments"][0]
    sensor = {**asset, "sensor_id": "banca-s4-" + uuid4().hex[:12]}
    # Device and dataProvider are local to the rehearsal; RoadSegment is only a reference.
    request("POST", f"{IOTA}/iot/devices", {"devices": [iota_device(sensor, PROVIDER)]}, IOTA_HEADERS)
    instant = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    receipt = {"entity": observation_id(sensor), "dateObserved": instant, "dataProvider": PROVIDER,
               "synthetic_data": True, "speed_kph": 32, "intensity": 21, "occupancy": 0.18}
    RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    client = connect()
    try:
        result = client.publish(f"/json/{API_KEY}/{sensor['sensor_id']}/attrs",
                                json.dumps({**PAYLOAD, "TimeInstant": instant}), qos=1)
        result.wait_for_publish(timeout=10)
        if not result.is_published():
            raise RuntimeError("MQTT sem confirmação.")
        receipt["mqtt_qos1"] = "confirmado"
        RECEIPT.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    finally:
        client.disconnect()
        client.loop_stop()
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Confere a última chave sem publicar novamente.")
    args = parser.parse_args()
    try:
        receipt = json.loads(RECEIPT.read_text(encoding="utf-8")) if args.check else publish()
        for delay in ((0,) if args.check else (0, 1, 2, 4, 8)):
            time.sleep(delay)
            evidence = inspect(receipt)
            if evidence["orion"] and evidence["valores_coincidem"]:
                break
        result = {**receipt, **evidence}
        print(json.dumps(result, ensure_ascii=False))
        if not evidence["orion"] or not evidence["valores_coincidem"]:
            raise SystemExit(2)
        if not args.check:
            VERIFIED.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Ensaio inconclusivo ({type(error).__name__}). Consulte o recibo com --check.") from None


if __name__ == "__main__":
    main()
