from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from ..deps import get_current_user, get_db
from ..models import Organization
from ..services.sync_service import run_sync_for_org

router = APIRouter(prefix="/sync", tags=["sync"])

scheduler: AsyncIOScheduler = None  # wired in main

@router.get("/schedule")
def get_schedule(current_user=Depends(get_current_user),
                 db: Session = Depends(get_db)):
    org = db.get(Organization, current_user.org_id)
    return {"interval_hours": org.sync_interval_hours}

@router.post("/schedule")
def set_schedule(interval_hours: int,
                 current_user=Depends(get_current_user),
                 db: Session = Depends(get_db)):
    org = db.get(Organization, current_user.org_id)
    org.sync_interval_hours = interval_hours
    db.commit()
    if scheduler:
        job_id = f"sync_org_{org.id}"
        if scheduler.get_job(job_id):
            scheduler.remove_job(job_id)
        scheduler.add_job(
            run_sync_for_org,
            IntervalTrigger(hours=interval_hours),
            args=[org.id],
            id=job_id,
            replace_existing=True,
        )
    return {"interval_hours": interval_hours}

@router.post("/run")
def run_now(current_user=Depends(get_current_user)):
    run_sync_for_org(current_user.org_id)
    return {"detail": "Sync started"}
