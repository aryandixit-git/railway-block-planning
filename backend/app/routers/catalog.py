"""
Read-only catalog endpoints (Phase 2 CRUD-read side):
sections, blocks, trains, routes, resources.
All require a valid token but any authenticated role may read.
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Block, Resource, Route, RailwaySection, Train
from app.schemas import BlockOut, ResourceOut, RouteOut, SectionOut, TrainOut
from app.security.auth import get_current_user

router = APIRouter(tags=["catalog"], dependencies=[Depends(get_current_user)])


@router.get("/sections", response_model=List[SectionOut])
def list_sections(db: Session = Depends(get_db)):
    return db.query(RailwaySection).all()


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
