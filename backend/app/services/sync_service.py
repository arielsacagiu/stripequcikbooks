from datetime import datetime, timedelta
from sqlalchemy.orm import Session
from ..database import SessionLocal
from ..models import Organization
from . import stripe_service, invoice_matching

def run_sync_for_org(org_id: int):
    db: Session = SessionLocal()
    org = db.get(Organization, org_id)
    if not org:
        db.close()
        return
    since = datetime.utcnow() - timedelta(days=1)
    charges = stripe_service.list_charges_since(since)
    for ch in charges:
        invoice_matching.process_charge(db, org, ch)

    payouts = stripe_service.list_payouts_since(since)
    for po in payouts:
        invoice_matching.process_payout(db, org, po)

    db.close()
