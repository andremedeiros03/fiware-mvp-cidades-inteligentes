
from pydantic import BaseModel, Field, ConfigDict


class Coordinate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(
        ge=-90,
        le=90,
        allow_inf_nan=False,
        description="Latitude em graus decimais"
    )

    longitude: float = Field(
        ge=-180,
        le=180,
        allow_inf_nan=False,
        description="Longitude em graus decimais"
    )


class RouteRequest(BaseModel):

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "origin": {
                        "latitude": -5.820513,
                        "longitude": -35.207869
                    },
                    "destination": {
                        "latitude": -5.807503,
                        "longitude": -35.203107
                    }
                }
            ]
        }
    )

    origin: Coordinate
    destination: Coordinate
