from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger
from .config import settings
from .database import Base, engine, SessionLocal
from .models import Organization
from .routers import auth, stripe_webhook, qbo_oauth, integrations, exceptions, reports, sync
from .services.sync_service import run_sync_for_org

scheduler = AsyncIOScheduler()

def init_scheduler():
    db = SessionLocal()
    try:
        orgs = db.query(Organization).all()
        for org in orgs:
            job_id = f"sync_org_{org.id}"
            scheduler.add_job(
                run_sync_for_org,
                IntervalTrigger(hours=org.sync_interval_hours),
                args=[org.id],
                id=job_id,
                replace_existing=True,
            )
    finally:
        db.close()

app = FastAPI(title="Stripe-QBO SaaS")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_URL, "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(bind=engine)

# wire scheduler into /sync router
sync.scheduler = scheduler

app.include_router(auth.router)
app.include_router(stripe_webhook.router)
app.include_router(qbo_oauth.router)
app.include_router(integrations.router)
app.include_router(exceptions.router)
app.include_router(reports.router)
app.include_router(sync.router)

@app.on_event("startup")
def on_startup():
    init_scheduler()
    scheduler.start()

@app.on_event("shutdown")
def on_shutdown():
    scheduler.shutdown()

@app.get("/health")
def health():
    return {"status": "ok"}
