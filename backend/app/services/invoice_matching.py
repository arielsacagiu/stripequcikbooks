from decimal import Decimal
from sqlalchemy.orm import Session
from ..models import StripeQBORecord, SyncException, SyncExceptionType
from . import stripe_service, qbo_service

def process_charge(db: Session, org, charge: dict):
    stripe_id = charge["id"]
    if db.query(StripeQBORecord).filter_by(stripe_id=stripe_id).first():
        return

    amount_cents = charge.get("amount") or charge.get("amount_received")
    gross = Decimal(amount_cents or 0) / 100
    currency = charge.get("currency", "usd")

    fee = Decimal("0")
    if charge.get("balance_transaction"):
        bt = stripe_service.get_balance_transaction(charge["balance_transaction"])
        if bt:
            fee = Decimal(bt.fee) / 100

    qbo_client = qbo_service.get_qbo_client(org.qbo_account)

    # Try metadata invoice_number
    metadata = charge.get("metadata", {}) or {}
    inv_ref = metadata.get("invoice_number") or metadata.get("invoice_id")
    qbo_invoice = None
    if inv_ref:
        qbo_invoice = qbo_service.find_invoice_by_number(qbo_client, inv_ref)

    status = "new_receipt"
    needs_review = False
    qbo_entity_id = None

    if qbo_invoice:
        pay_id = qbo_service.record_invoice_payment(qbo_client, org, qbo_invoice, gross)
        status = "matched"
        qbo_entity_id = pay_id
    else:
        # Attempt fallback matching by customer email + amount if possible
        customer_name = None
        customer_email = None
        if charge.get("customer"):
            customer = stripe_service.get_customer(charge["customer"])
            if customer:
                customer_name = customer.get("name")
                customer_email = customer.get("email")

        if customer_email:
            alt_inv = qbo_service.find_open_invoice(qbo_client, customer_email, gross, currency)
            if alt_inv:
                pay_id = qbo_service.record_invoice_payment(qbo_client, org, alt_inv, gross)
                status = "matched"
                qbo_entity_id = pay_id
            else:
                cust_ref = qbo_service.get_or_create_customer(qbo_client, customer_name, customer_email)
                sr_id = qbo_service.create_sales_receipt(qbo_client, org, cust_ref, gross, "Stripe sale")
                status = "new_receipt"
                qbo_entity_id = sr_id
                needs_review = True
        else:
            # No customer email, create a sales receipt as fallback
            cust_ref = qbo_service.get_or_create_customer(qbo_client, customer_name, customer_email)
            sr_id = qbo_service.create_sales_receipt(qbo_client, org, cust_ref, gross, "Stripe sale")
            status = "new_receipt"
            qbo_entity_id = sr_id
            needs_review = True

    if fee > 0:
        qbo_service.record_stripe_fee_expense(qbo_client, org, fee)

    rec = StripeQBORecord(
        org_id=org.id,
        stripe_id=stripe_id,
        qbo_id=qbo_entity_id,
        type="charge",
        status=status,
        needs_review=needs_review,
        amount=float(gross),
        currency=currency,
    )
    db.add(rec)
    if needs_review:
        db.add(SyncException(
            org_id=org.id,
            stripe_object_id=stripe_id,
            type=SyncExceptionType.UNMATCHED_INVOICE,
            message="No matching invoice found",
        ))
    db.commit()


def process_refund(db: Session, org, refund: dict):
    stripe_id = refund["id"]
    if db.query(StripeQBORecord).filter_by(stripe_id=stripe_id).first():
        return

    amount_cents = refund.get("amount")
    amount = Decimal(amount_cents or 0) / 100
    currency = refund.get("currency", "usd")

    qbo_client = qbo_service.get_qbo_client(org.qbo_account)

    je_id = qbo_service.record_stripe_refund_expense(qbo_client, org, amount)

    rec = StripeQBORecord(
        org_id=org.id,
        stripe_id=stripe_id,
        qbo_id=je_id,
        type="refund",
        status="refunded",
        needs_review=False,
        amount=float(amount),
        currency=currency,
    )
    db.add(rec)
    db.commit()


def process_payout(db: Session, org, payout: dict):
    stripe_id = payout["id"]
    if db.query(StripeQBORecord).filter_by(stripe_id=stripe_id).first():
        return

    amount_cents = payout.get("amount")
    amount = Decimal(amount_cents or 0) / 100
    currency = payout.get("currency", "usd")

    qbo_client = qbo_service.get_qbo_client(org.qbo_account)

    # Record transfer from clearing to bank
    transfer_id = qbo_service.record_transfer(qbo_client, org, amount)

    rec = StripeQBORecord(
        org_id=org.id,
        stripe_id=stripe_id,
        qbo_id=transfer_id,
        type="payout",
        status="transferred",
        needs_review=False,
        amount=float(amount),
        currency=currency,
    )
    db.add(rec)
    db.commit()
