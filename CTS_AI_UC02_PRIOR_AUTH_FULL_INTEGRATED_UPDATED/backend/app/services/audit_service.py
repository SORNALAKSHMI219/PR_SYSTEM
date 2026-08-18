from sqlalchemy.ext.asyncio import AsyncSession
from app.db.models import AuditEvent
async def record_audit(db,event_type,request_id,payload,actor="system"):
    event=AuditEvent(event_type=event_type,request_id=request_id,actor=actor,payload=payload); db.add(event); await db.flush(); return event
