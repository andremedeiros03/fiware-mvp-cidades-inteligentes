"""Provisionamento complementar: não substitui o setup original."""
import argparse
from pathlib import Path
from sprint1.common import *

def road_entity(s):
    return {'id':road_id(s),'type':'RoadSegment','name':prop(s['name']),
        'location':geo(s['geometry']),'startPoint':geo({'type':'Point','coordinates':s['geometry']['coordinates'][0]}),
        'endPoint':geo({'type':'Point','coordinates':s['geometry']['coordinates'][-1]}),
        'length':prop(s['length_m']/1000,unitCode='KMT'),'referenceSpeed':prop(s['reference_speed_kph'],unitCode='KMH'),
        'osmEdge':prop(s['edge']),'corridorId':prop(s['corridor'])}

def sensor_entity(s):
    return {'id':'urn:ngsi-ld:Device:'+s['sensor_id'],'type':'Device','name':prop(s['sensor_id']),
        'location':geo({'type':'Point','coordinates':s['sensor_location']}),'controlledProperty':prop(['trafficFlow','speed','occupancy']),
        'refRoadSegment':rel(road_id(s)),'refObservation':rel(observation_id(s)),'corridorId':prop(s['corridor']),'simulated':prop(True)}

def signal_entity(s):
    result = {'id':device_id(s),'type':'Device','name':prop(s['id']),'location':geo({'type':'Point','coordinates':s['location']}),
        'refRoadSegment':rel('urn:ngsi-ld:RoadSegment:'+s['road_segment_id']),'corridorId':prop(s['corridor']),
        'signalState':prop('unknown'),'simulated':prop(True),'osmTaggedSignal':prop(s['osm_tagged_signal'])}
    if s["id"].startswith("s4-semaforo-"):
        result.update(signalPlan=prop("normal"), greenDuration=prop(30, unitCode="SEC"))
    return result


def create_expansion_entity(entity):
    context = [*CONTEXT, {name: NS + name for name in ("signalPlan", "greenDuration")}]
    url = f'{ORION}/ngsi-ld/v1/entities'
    status, _ = request('POST', url, {**entity, '@context': context}, LD_HEADERS, accept=(201,409))
    if status == 409 and "signalPlan" in entity:
        _, existing = request('GET', f"{url}/{entity['id']}", headers={'NGSILD-Tenant': TENANT})
        missing = {name: entity[name] for name in ("signalPlan", "greenDuration")
                   if NS + name not in existing and name not in existing}
        if missing:
            request('POST', f"{url}/{entity['id']}/attrs", {**missing, '@context': context},
                    LD_HEADERS, accept=(204,))

def iota_device(s, provider='simulador-sprint1'):
    return {'device_id':s['sensor_id'],'entity_name':observation_id(s),'entity_type':'TrafficFlowObserved','apikey':API_KEY,'transport':'MQTT',
        'attributes':[{'object_id':'v','name':'averageVehicleSpeed','type':'Number'}, {'object_id':'q','name':'intensity','type':'Number'}, {'object_id':'o','name':'occupancy','type':'Number'}, {'name':'congested','type':'Boolean','expression':'o > 0.25'}, {'name':'dateObserved','type':'DateTime','expression':'TimeInstant'}],
        'static_attributes':[{'name':'refRoadSegment','type':'Relationship','value':road_id(s)}, {'name':'laneId','type':'Number','value':1}, {'name':'laneDirection','type':'Text','value':'forward'}, {'name':'location','type':'geo:json','value':{'type':'Point','coordinates':s['sensor_location']}}, {'name':'dataProvider','type':'Text','value':provider}]}

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--inventory', type=Path, default=OUT)
    args=p.parse_args()
    inv=load_inventory(args.inventory)
    expanded = inv.get("version") == "zona-sul-v1"
    provider = "simulador-zona-sul-v1" if expanded else "simulador-sprint1"
    if expanded and (any(not s["sensor_id"].startswith("s4-sensor-") or not s["id"].startswith("s4-") for s in inv["segments"])
                     or any(not s["id"].startswith("s4-semaforo-") for s in inv["signals"])):
        raise RuntimeError("O inventário expandido contém identificador fora do namespace da Sprint 4.")
    entities=[road_entity(s) for s in inv['segments']]+[sensor_entity(s) for s in inv['segments']]+[signal_entity(s) for s in inv['signals']]
    if args.dry_run:
        print(json.dumps({'entities': len(entities), 'iot_devices': len(inv['segments']), 'provider': provider})); return
    _,groups=request('GET',f'{IOTA}/iot/services',headers=IOTA_HEADERS)
    if not any(g['apikey']==API_KEY for g in groups['services']): raise SystemExit('Execute o provisionamento original antes da expansão.')
    for ent in entities:
        if expanded:
            create_expansion_entity(ent)
        else:
            upsert(ent)
        print('Orion:',ent['id'])
    for s in inv['segments']:
        status,_=request('GET',f"{IOTA}/iot/devices/{s['sensor_id']}",headers=IOTA_HEADERS,accept=(200,404))
        if status==404: request('POST',f'{IOTA}/iot/devices',{'devices':[iota_device(s, provider)]},IOTA_HEADERS)
        print('IoT Agent:',s['sensor_id'], 'registrado' if status==404 else 'já existe (mantido)')
    print('Provisionamento concluído.')
if __name__=='__main__': main()
