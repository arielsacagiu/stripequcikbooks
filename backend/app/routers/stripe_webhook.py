from fastapi import APIRouter, Request, HTTPException, BackgroundTasks, Depends
import stripe
from sqlalchemy.orm import Session
from ..config import settings
from ..database import SessionLocal
from ..models import Organization
from ..services import invoice_matching

router = APIRouter(prefix="/webhook", tags=["stripe"])

stripe.api_key = settings.STRIPE_API_KEY

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

@router.post("/stripe")
async def stripe_webhook(request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    payload = await request.body()
    sig = request.headers.get("stripe-signature")
    try:
        event = stripe.Webhook.construct_event(payload, sig, settings.STRIPE_WEBHOOK_SECRET)
    except Exception:
        raise HTTPException(400, "Invalid signature")
    t = event["type"]
    obj = event["data"]["object"]
    # For demo: assume single-tenant org id=1
    org = db.get(Organization, 1)
    if not org:
        raise HTTPException(500, "Org not configured")
    if t in ("charge.succeeded", "payment_intent.succeeded"):
        background_tasks.add_task(invoice_matching.process_charge, db, org, obj)
    elif t in ("refund.created", "refund.updated"):
        background_tasks.add_task(invoice_matching.process_refund, db, org, obj)
    elif t == "charge.refunded":
        # Event object is a Charge; dispatch each refund
        refunds = (obj.get("refunds") or {}).get("data", [])
        for r in refunds:
            background_tasks.add_task(invoice_matching.process_refund, db, org, r)
    elif t == "payout.paid":
        background_tasks.add_task(invoice_matching.process_payout, db, org, obj)
    return {"received": True}
