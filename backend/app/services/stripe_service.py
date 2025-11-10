import stripe
from datetime import datetime, timezone
from . import qbo_service  # if needed later
from ..config import settings

stripe.api_key = settings.STRIPE_API_KEY

def get_balance_transaction(bt_id: str):
    try:
        return stripe.BalanceTransaction.retrieve(bt_id)
    except Exception as e:
        print(f"BT fetch error {bt_id}: {e}")
        return None

def get_customer(cust_id: str):
    try:
        return stripe.Customer.retrieve(cust_id)
    except Exception as e:
        print(f"Customer fetch error {cust_id}: {e}")
        return None

def list_charges_since(dt: datetime):
    ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
    return [c for c in stripe.Charge.list(created={"gte": ts}).auto_paging_iter()]

def list_refunds_since(dt: datetime):
    ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
    return [r for r in stripe.Refund.list(created={"gte": ts}).auto_paging_iter()]

def list_payouts_since(dt: datetime):
    ts = int(dt.replace(tzinfo=timezone.utc).timestamp())
    return [p for p in stripe.Payout.list(created={"gte": ts}).auto_paging_iter()]
