import re, secrets
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from app.models import Enquiry, Job, AuditLog, OutboxMessage

ALLOWED_TRANSITIONS = {
    "new": {"assessed"},
    "assessed": {"quoted"},
    "quoted": {"approved"},
    "approved": {"in_progress"},
    "in_progress": {"ready_for_collection"},
    "ready_for_collection": {"completed"},
    "completed": set(),
}

def triage(description: str):
    text = description.lower()
    if any(w in text for w in ["accident", "collision", "crash", "unsafe", "brake", "steering"]):
        return "safety_review", "high", "Flag for prompt staff assessment. Do not promise roadworthiness or diagnose safety from this description."
    if any(w in text for w in ["wheel", "alloy", "rim", "curb", "kerb"]):
        return "wheel_repair", "normal", "Route to the wheel-repair assessment queue. Staff must confirm repairability and quote."
    if any(w in text for w in ["paint", "panel", "dent", "scratch", "bumper", "body"]):
        return "panel_repair", "normal", "Route to the panel-repair assessment queue. Request photos and arrange an inspection if needed."
    if any(w in text for w in ["book", "booking", "appointment", "quote", "estimate"]):
        return "booking_or_quote", "normal", "Collect preferred dates and required details; staff must confirm availability and pricing."
    return "general_enquiry", "normal", "Needs staff review to determine the correct team and next step."

def audit(db: Session, actor: str, action: str, entity_type: str, entity_id, detail=""):
    db.add(AuditLog(actor=actor, action=action, entity_type=entity_type, entity_id=str(entity_id), detail=detail[:2000]))

def create_enquiry(db: Session, data: dict, actor: str):
    key = data.get("idempotency_key") or secrets.token_urlsafe(18)
    existing = db.query(Enquiry).filter_by(idempotency_key=key).first()
    if existing: return existing, False
    category, priority, recommendation = triage(data["description"])
    item = Enquiry(idempotency_key=key, customer_name=data["customer_name"].strip(), email=data["email"].strip().lower(),
                   phone=data.get("phone", "").strip(), vehicle=data.get("vehicle", "").strip(),
                   description=data["description"].strip(), category=category, priority=priority,
                   recommendation=recommendation, status="pending_review")
    db.add(item); db.flush()
    audit(db, actor, "enquiry.created", "enquiry", item.id, f"category={category}; priority={priority}")
    db.commit(); db.refresh(item)
    return item, True

def approve_enquiry(db: Session, enquiry: Enquiry, actor: str):
    if enquiry.status != "pending_review": raise ValueError("Only enquiries pending review can be approved")
    if enquiry.job: raise ValueError("A job already exists for this enquiry")
    job = Job(enquiry_id=enquiry.id, job_number=f"WF-{datetime.now(timezone.utc):%y%m%d}-{secrets.token_hex(3).upper()}", status="new")
    enquiry.status = "approved"
    db.add(job); db.flush()
    audit(db, actor, "enquiry.approved", "enquiry", enquiry.id, f"job={job.job_number}")
    db.commit(); db.refresh(job)
    return job

def transition_job(db: Session, job: Job, new_status: str, actor: str):
    if new_status not in ALLOWED_TRANSITIONS.get(job.status, set()):
        raise ValueError(f"Invalid status transition: {job.status} -> {new_status}")
    old = job.status; job.status = new_status; job.updated_at = datetime.now(timezone.utc)
    audit(db, actor, "job.status_changed", "job", job.id, f"{old} -> {new_status}")
    db.commit(); db.refresh(job)
    return job

def create_update(db: Session, job: Job, body: str, actor: str):
    if not body.strip(): raise ValueError("Message cannot be empty")
    msg = OutboxMessage(job_id=job.id, recipient=job.enquiry.email, body=body.strip(), status="draft")
    db.add(msg); db.flush()
    audit(db, actor, "customer_update.drafted", "outbox", msg.id, f"job={job.job_number}")
    db.commit(); db.refresh(msg)
    return msg

def mark_update_sent(db: Session, msg: OutboxMessage, actor: str):
    if msg.status != "draft": raise ValueError("Only draft updates can be marked sent")
    # This demo records a simulated send. It does not transmit email or SMS.
    msg.status = "sent_simulated"
    audit(db, actor, "customer_update.sent_simulated", "outbox", msg.id, "Stored locally; no external message was transmitted")
    db.commit(); db.refresh(msg)
    return msg

def valid_email(value: str):
    return bool(re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value or ""))
