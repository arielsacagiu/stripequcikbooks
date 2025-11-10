from typing import Optional
from decimal import Decimal

from intuitlib.client import AuthClient
from quickbooks import QuickBooks
from quickbooks.objects.customer import Customer
from quickbooks.objects.invoice import Invoice
from quickbooks.objects.payment import Payment
from quickbooks.objects.salesreceipt import SalesReceipt
from quickbooks.objects.account import Account
from quickbooks.objects.journalentry import JournalEntry, JournalEntryLineDetail, Line
from quickbooks.objects.base import Ref, LinkedTxn
from quickbooks.objects.transfer import Transfer

from ..config import settings
from ..models import QuickBooksAccount, Organization


# ---------- CORE CLIENT ----------

def get_qbo_client(qbo_account: QuickBooksAccount) -> QuickBooks:
    if not qbo_account or not qbo_account.refresh_token or not qbo_account.realm_id:
        raise ValueError("QuickBooks not connected for this org")

    auth_client = AuthClient(
        client_id=settings.QBO_CLIENT_ID,
        client_secret=settings.QBO_CLIENT_SECRET,
        environment=settings.QBO_ENV,
        redirect_uri=settings.QBO_REDIRECT_URI,
    )

    # QuickBooks SDK will use refresh_token internally when saving
    client = QuickBooks(
        auth_client=auth_client,
        refresh_token=qbo_account.refresh_token,
        company_id=qbo_account.realm_id,
    )
    return client


# ---------- ACCOUNT HELPERS ----------

def ensure_account(qb: QuickBooks, name: str, acct_type: str, acct_subtype: Optional[str] = None) -> str:
    """
    Ensure an Account exists, return Id.
    acct_type: e.g. 'Bank', 'Expense'
    """
    query = f"SELECT Id, Name FROM Account WHERE Name = '{name}'"
    res = qb.query(query)
    if res:
        return res[0].Id

    acct = Account()
    acct.Name = name
    acct.AccountType = acct_type
    if acct_subtype:
        acct.AccountSubType = acct_subtype
    acct.save(qb=qb)
    return acct.Id


def get_clearing_account_id(qb: QuickBooks, org: Organization) -> str:
    # If you later store per-org mapping in DB, read it there.
    # For now, use env defaults or auto-create.
    if settings.QBO_CLEARING_ACCT_ID and settings.QBO_CLEARING_ACCT_ID != "0":
        return settings.QBO_CLEARING_ACCT_ID
    return ensure_account(qb, "Stripe Clearing", "Bank", "CashOnHand")


def get_fee_account_id(qb: QuickBooks, org: Organization) -> str:
    if settings.QBO_FEE_ACCT_ID and settings.QBO_FEE_ACCT_ID != "0":
        return settings.QBO_FEE_ACCT_ID
    return ensure_account(qb, "Stripe Fees", "Expense", "BankCharges")


def get_refund_account_id(qb: QuickBooks, org: Organization) -> str:
    """
    Returns the account to book customer refunds (contra-revenue/expense).
    Creates a default 'Stripe Refunds' expense account if not configured.
    """
    # If you later add a settings.QBO_REFUND_ACCT_ID, prefer it here.
    return ensure_account(qb, "Stripe Refunds", "Expense")


def get_bank_account_id(qb: QuickBooks, org: Organization) -> str:
    if settings.QBO_BANK_ACCT_ID and settings.QBO_BANK_ACCT_ID != "0":
        return settings.QBO_BANK_ACCT_ID
    # Fallback: try to find main Checking
    res = qb.query("SELECT Id, Name FROM Account WHERE AccountType = 'Bank' AND AccountSubType = 'Checking'")
    if res:
        return res[0].Id
    # Or create generic bank
    return ensure_account(qb, "Stripe Settlements Bank", "Bank", "Checking")


# ---------- CUSTOMER HELPERS ----------

def get_or_create_customer(qb: QuickBooks, name: Optional[str], email: Optional[str]) -> Ref:
    if email:
        q = f"SELECT Id, DisplayName FROM Customer WHERE PrimaryEmailAddr.Address = '{email}'"
        res = qb.query(q)
        if res:
            return Ref(res[0].Id, res[0].DisplayName)

    if name:
        q = f"SELECT Id, DisplayName FROM Customer WHERE DisplayName = '{name}'"
        res = qb.query(q)
        if res:
            return Ref(res[0].Id, res[0].DisplayName)

    cust = Customer()
    cust.DisplayName = name or (email or "Stripe Customer")
    if email:
        cust.PrimaryEmailAddr = {"Address": email}
    cust.save(qb=qb)
    return Ref(cust.Id, cust.DisplayName)


# ---------- INVOICE LOOKUPS ----------

def find_invoice_by_number(qb: QuickBooks, number: str) -> Optional[Invoice]:
    q = f"SELECT * FROM Invoice WHERE DocNumber = '{number}'"
    res = qb.query(q)
    return res[0] if res else None


def find_open_invoice(qb: QuickBooks, email: str, amount: Decimal, currency: str) -> Optional[Invoice]:
    # 1. find customer by email
    q_cust = f"SELECT Id FROM Customer WHERE PrimaryEmailAddr.Address = '{email}'"
    cust_res = qb.query(q_cust)
    if not cust_res:
        return None
    cust_id = cust_res[0].Id

    # 2. find open invoices for that customer with same amount
    q_inv = f"SELECT * FROM Invoice WHERE CustomerRef = '{cust_id}' AND Balance > 0"
    invs = qb.query(q_inv)
    for inv in invs:
        # Use TotalAmt or Balance; adjust if partial allowed
        if Decimal(str(inv.TotalAmt)) == amount:
            return inv
    return None


# ---------- PAYMENT / SALES RECEIPT ----------

def record_invoice_payment(
    qb: QuickBooks,
    org: Organization,
    invoice: Invoice,
    amount: Decimal,
) -> str:
    """
    Create Payment linked to Invoice, deposit to clearing account.
    Returns Payment Id.
    """
    clearing_acct_id = get_clearing_account_id(qb, org)

    p = Payment()
    p.CustomerRef = invoice.CustomerRef
    p.TotalAmt = float(amount)

    line = Line()
    line.Amount = float(amount)
    line.LinkedTxn = [LinkedTxn(TxnId=invoice.Id, TxnType="Invoice")]
    p.Line = [line]

    p.DepositToAccountRef = Ref(clearing_acct_id)
    p.save(qb=qb)
    return p.Id


def create_sales_receipt(
    qb: QuickBooks,
    org: Organization,
    customer_ref: Ref,
    amount: Decimal,
    description: str,
) -> str:
    """
    Create SalesReceipt deposited to clearing account.
    Returns SalesReceipt Id.
    """
    clearing_acct_id = get_clearing_account_id(qb, org)

    sr = SalesReceipt()
    sr.CustomerRef = customer_ref
    sr.DepositToAccountRef = Ref(clearing_acct_id)

    line = Line()
    line.Amount = float(amount)
    line.DetailType = "SalesItemLineDetail"
    line.SalesItemLineDetail = {
        "Qty": 1,
        "UnitPrice": float(amount),
        "ItemRef": {"value": "1", "name": description or "Stripe Sale"},
    }
    sr.Line = [line]

    sr.save(qb=qb)
    return sr.Id


# ---------- FEES AS EXPENSE / JOURNAL ----------

def record_stripe_fee_expense(
    qb: QuickBooks,
    org: Organization,
    fee_amount: Decimal,
) -> str:
    """
    Record Stripe fee as JournalEntry:
      Dr Stripe Fees (expense)
      Cr Stripe Clearing (bank)
    Returns JournalEntry Id.
    """
    if fee_amount <= 0:
        return ""

    clearing_acct_id = get_clearing_account_id(qb, org)
    fee_acct_id = get_fee_account_id(qb, org)

    je = JournalEntry()
    lines = []

    # Debit fee expense
    l1 = Line()
    l1.Amount = float(fee_amount)
    l1.DetailType = "JournalEntryLineDetail"
    l1.JournalEntryLineDetail = JournalEntryLineDetail()
    l1.JournalEntryLineDetail.PostingType = "Debit"
    l1.JournalEntryLineDetail.AccountRef = Ref(fee_acct_id)
    lines.append(l1)

    # Credit clearing
    l2 = Line()
    l2.Amount = float(fee_amount)
    l2.DetailType = "JournalEntryLineDetail"
    l2.JournalEntryLineDetail = JournalEntryLineDetail()
    l2.JournalEntryLineDetail.PostingType = "Credit"
    l2.JournalEntryLineDetail.AccountRef = Ref(clearing_acct_id)
    lines.append(l2)

    je.Line = lines
    je.save(qb=qb)
    return je.Id


def record_stripe_refund_expense(
    qb: QuickBooks,
    org: Organization,
    refund_amount: Decimal,
) -> str:
    """
    Record a customer refund as a JournalEntry:
      Dr Stripe Refunds (expense)
      Cr Stripe Clearing (bank)
    Returns JournalEntry Id.
    """
    if refund_amount <= 0:
        return ""

    clearing_acct_id = get_clearing_account_id(qb, org)
    refund_acct_id = get_refund_account_id(qb, org)

    je = JournalEntry()
    lines = []

    # Debit refunds expense (contra revenue)
    l1 = Line()
    l1.Amount = float(refund_amount)
    l1.DetailType = "JournalEntryLineDetail"
    l1.JournalEntryLineDetail = JournalEntryLineDetail()
    l1.JournalEntryLineDetail.PostingType = "Debit"
    l1.JournalEntryLineDetail.AccountRef = Ref(refund_acct_id)
    lines.append(l1)

    # Credit clearing (funds leave Stripe)
    l2 = Line()
    l2.Amount = float(refund_amount)
    l2.DetailType = "JournalEntryLineDetail"
    l2.JournalEntryLineDetail = JournalEntryLineDetail()
    l2.JournalEntryLineDetail.PostingType = "Credit"
    l2.JournalEntryLineDetail.AccountRef = Ref(clearing_acct_id)
    lines.append(l2)

    je.Line = lines
    je.save(qb=qb)
    return je.Id


# ---------- PAYOUT TRANSFER ----------

def record_transfer(
    qb: QuickBooks,
    org: Organization,
    amount: Decimal,
) -> str:
    """
    Transfer from Stripe Clearing to Bank.
    Used for Stripe payouts.
    Returns Transfer Id.
    """
    if amount <= 0:
        return ""

    clearing_acct_id = get_clearing_account_id(qb, org)
    bank_acct_id = get_bank_account_id(qb, org)

    t = Transfer()
    t.Amount = float(amount)
    t.FromAccountRef = Ref(clearing_acct_id)
    t.ToAccountRef = Ref(bank_acct_id)
    t.save(qb=qb)
    return t.Id
