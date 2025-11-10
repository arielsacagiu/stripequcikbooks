from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from ..deps import get_current_user, get_db
from ..models import SyncException

router = APIRouter(prefix="/exceptions", tags=["exceptions"])

@router.get("")
def list_exceptions(current_user=Depends(get_current_user),
                    db: Session = Depends(get_db)):
    rows = db.query(SyncException).filter_by(
        org_id=current_user.org_id,
        resolved=False
    ).all()
    return rows

@router.post("/{ex_id}/resolve")
def resolve_exception(ex_id: int,
                      notes: str = "",
                      current_user=Depends(get_current_user),
                      db: Session = Depends(get_db)):
    ex = db.get(SyncException, ex_id)
    if not ex or ex.org_id != current_user.org_id:
        raise HTTPException(404, "Not found")
    ex.resolved = True
    ex.resolution_notes = notes
    db.commit()
    return {"status": "resolved"}
