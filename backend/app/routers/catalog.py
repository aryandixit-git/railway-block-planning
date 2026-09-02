"""
Read-only catalog endpoints (Phase 2 CRUD-read side):
sections, blocks, trains, routes, resources.
All require a valid token but any authenticated role may read.
"""
from typing import List, Optional

import json
import re

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import IS_SQLITE, Block, Resource, Route, RailwaySection, Train
from app.schemas import BlockOut, ResourceOut, RouteOut, SectionOut, TrainOut
from app.security.auth import get_current_user

router = APIRouter(tags=["catalog"], dependencies=[Depends(get_current_user)])


def _wkt_to_geojson(wkt: Optional[str]) -> Optional[dict]:
    """SQLite-path fallback: the geometry column is Text holding raw WKT such as
    'SRID=4326;LINESTRING(lon lat, ...)'. Parse it into a GeoJSON LineString so the
    frontend gets the same shape it would from PostGIS ST_AsGeoJSON."""
    if not wkt:
        return None
    m = re.search(r"LINESTRING\s*\(([^)]*)\)", wkt, re.IGNORECASE)
    if not m:
        return None
    coords = []
    for pair in m.group(1).split(","):
        parts = pair.split()
        if len(parts) >= 2:
            coords.append([float(parts[0]), float(parts[1])])
    if not coords:
        return None
    return {"type": "LineString", "coordinates": coords}


@router.get("/sections", response_model=List[SectionOut])
def list_sections(db: Session = Depends(get_db)):
    if IS_SQLITE:
        # geometry column is Text; parse stored WKT into GeoJSON.
        return [
            SectionOut(section_id=s.section_id, name=s.name,
                       geometry=_wkt_to_geojson(s.geometry))
            for s in db.query(RailwaySection).all()
        ]
    # PostGIS: use the genuine spatial function to emit GeoJSON.
    rows = db.query(
        RailwaySection.section_id,
        RailwaySection.name,
        func.ST_AsGeoJSON(RailwaySection.geometry),
    ).all()
    return [
        SectionOut(section_id=sid, name=name,
                   geometry=json.loads(gj) if gj else None)
        for sid, name, gj in rows
    ]


@router.get("/blocks", response_model=List[BlockOut])
def list_blocks(track_id: Optional[int] = Query(default=None), db: Session = Depends(get_db)):
    q = db.query(Block)
    if track_id is not None:
        q = q.filter(Block.track_id == track_id)
    return q.all()


@router.get("/trains", response_model=List[TrainOut])
def list_trains(db: Session = Depends(get_db)):
    return db.query(Train).all()


@router.get("/routes", response_model=List[RouteOut])
def list_routes(db: Session = Depends(get_db)):
    return db.query(Route).all()


@router.get("/resources", response_model=List[ResourceOut])
def list_resources(db: Session = Depends(get_db)):
    return db.query(Resource).all()
