"""Intersect instrumented geometries with the official IBGE neighborhood layer."""
import geopandas as gpd
from shapely.geometry import shape

from geodata.expand_south import IBGE, SOUTH
from geodata.network import OUT, write_json
from sprint1.common import load_inventory


def main():
    data = gpd.read_file(OUT / "RN_bairros_CD2022.gpkg").to_crs(32725)
    relevant = data.loc[data["CD_MUN"].astype(str).isin(("2408102", "2403251"))]
    municipal = {str(code): (group["NM_MUN"].iloc[0], group.geometry.union_all())
                 for code, group in relevant.groupby("CD_MUN")}
    mapped = relevant.geometry.union_all()
    segments = load_inventory(SOUTH)["segments"]
    lines = gpd.GeoSeries([shape(s["geometry"]) for s in segments], crs=4326).to_crs(32725)
    result = {}
    for segment, line in zip(segments, lines, strict=True):
        portions = []
        for code, (name, polygon) in municipal.items():
            part = line.intersection(polygon).length
            if part >= 0.1:
                portions.append({"municipality": name, "ibge_code": code, "length_m": round(part, 2)})
        unknown = line.difference(mapped).length
        if unknown >= 0.1:
            portions.append({"municipality": None, "length_m": round(unknown, 2)})
        result[segment["id"]] = portions
    write_json(SOUTH / "jurisdictions.json", {"source": IBGE, "method": "interseção com bairros do Censo 2022",
                                              "segments": result})


if __name__ == "__main__":
    main()
