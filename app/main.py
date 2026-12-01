import csv, io, secrets
from fastapi import FastAPI, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import desc
from app.database import Base, engine, get_db
from app.models import User, Enquiry, Job, OutboxMessage, AuditLog
from app.security import hash_password, verify_password, sign_session, require_user, require_staff, require_admin, csrf_token, verify_csrf
from app.services import create_enquiry, approve_enquiry, transition_job, create_update, mark_update_sent, valid_email
from app.config import settings

Base.metadata.create_all(bind=engine)
if not settings.secret_key and __import__("os").getenv("PYTEST_CURRENT_TEST") is None:
    raise RuntimeError("SECRET_KEY is required. Copy .env.example to .env and set a unique random secret.")

app = FastAPI(title=settings.app_name, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    return response

def render(request: Request, name: str, context: dict, status_code=200):
    token = csrf_token(request)
    response = templates.TemplateResponse(name, {"request": request, "csrf": token, "user": require_user(request) if request.cookies.get("workshop_session") else None, **context}, status_code=status_code)
    if not request.cookies.get("csrf_token"):
        response.set_cookie("csrf_token", token, httponly=False, samesite="lax", secure=settings.cookie_secure)
    return response

def redirect(path: str): return RedirectResponse(path, status_code=303)

@app.get("/health")
def health(): return {"status": "ok", "service": "workshopflow"}

@app.get("/ready")
def ready(db: Session = Depends(get_db)):
    db.execute(__import__('sqlalchemy').text("SELECT 1"))
    return {"status": "ready"}

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return render(request, "login.html", {"error": None})

@app.post("/login")
def login(request: Request, username: str = Form(...), password: str = Form(...), csrf: str = Form(...), db: Session = Depends(get_db)):
    verify_csrf(request, csrf)
    user = db.query(User).filter_by(username=username.strip(), active=1).first()
    if not user or not verify_password(password, user.password_hash):
        return render(request, "login.html", {"error": "Invalid username or password"}, 401)
    response = redirect("/")
    response.set_cookie("workshop_session", sign_session(user.id, user.username, user.role), httponly=True, secure=settings.cookie_secure, samesite="lax", max_age=settings.session_max_age)
    return response

@app.post("/logout")
def logout(request: Request, csrf: str = Form(...)):
    verify_csrf(request, csrf)
    response = redirect("/login"); response.delete_cookie("workshop_session"); return response

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    require_staff(request)
    counts = {"enquiries": db.query(Enquiry).count(), "pending": db.query(Enquiry).filter_by(status="pending_review").count(),
              "active_jobs": db.query(Job).filter(Job.status.notin_(["completed"])).count(), "completed": db.query(Job).filter_by(status="completed").count()}
    enquiries = db.query(Enquiry).order_by(desc(Enquiry.created_at)).limit(8).all()
    jobs = db.query(Job).options(joinedload(Job.enquiry)).order_by(desc(Job.updated_at)).limit(8).all()
    return render(request, "dashboard.html", {"counts": counts, "enquiries": enquiries, "jobs": jobs})

@app.get("/enquiries", response_class=HTMLResponse)
def enquiries_page(request: Request, db: Session = Depends(get_db)):
    require_staff(request)
    items = db.query(Enquiry).order_by(desc(Enquiry.created_at)).all()
    return render(request, "enquiries.html", {"items": items})

@app.get("/enquiries/new", response_class=HTMLResponse)
def new_enquiry_page(request: Request):
    require_staff(request)
    return render(request, "enquiry_new.html", {"error": None, "idempotency_key": secrets.token_urlsafe(24)})

@app.post("/enquiries/new")
def new_enquiry(request: Request, customer_name: str = Form(...), email: str = Form(...), phone: str = Form(""), vehicle: str = Form(""), description: str = Form(...), csrf: str = Form(...), idempotency_key: str = Form(...), db: Session = Depends(get_db)):
    user = require_staff(request); verify_csrf(request, csrf)
    if len(customer_name.strip()) < 2 or len(description.strip()) < 8 or len(description) > 5000 or not valid_email(email):
        return render(request, "enquiry_new.html", {"error": "Enter a valid name, email and description (8–5000 characters).", "idempotency_key": idempotency_key}, 422)
    item, _ = create_enquiry(db, {"customer_name": customer_name, "email": email, "phone": phone[:40], "vehicle": vehicle[:160], "description": description, "idempotency_key": idempotency_key}, user["username"])
    return redirect(f"/enquiries/{item.id}")

@app.get("/enquiries/{enquiry_id}", response_class=HTMLResponse)
def enquiry_detail(request: Request, enquiry_id: int, db: Session = Depends(get_db)):
    require_staff(request)
    item = db.query(Enquiry).options(joinedload(Enquiry.job)).filter_by(id=enquiry_id).first()
    if not item: raise HTTPException(404, "Enquiry not found")
    return render(request, "enquiry_detail.html", {"item": item, "error": None})

@app.post("/enquiries/{enquiry_id}/approve")
def approve(request: Request, enquiry_id: int, csrf: str = Form(...), db: Session = Depends(get_db)):
    user = require_staff(request); verify_csrf(request, csrf)
    item = db.query(Enquiry).filter_by(id=enquiry_id).first()
    if not item: raise HTTPException(404, "Enquiry not found")
    try: job = approve_enquiry(db, item, user["username"])
    except ValueError as exc: raise HTTPException(409, str(exc))
    return redirect(f"/jobs/{job.id}")

@app.get("/jobs", response_class=HTMLResponse)
def jobs_page(request: Request, db: Session = Depends(get_db)):
    require_staff(request)
    jobs = db.query(Job).options(joinedload(Job.enquiry)).order_by(desc(Job.updated_at)).all()
    return render(request, "jobs.html", {"jobs": jobs})

@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_detail(request: Request, job_id: int, db: Session = Depends(get_db)):
    require_staff(request)
    job = db.query(Job).options(joinedload(Job.enquiry)).filter_by(id=job_id).first()
    if not job: raise HTTPException(404, "Job not found")
    messages = db.query(OutboxMessage).filter_by(job_id=job.id).order_by(desc(OutboxMessage.created_at)).all()
    return render(request, "job_detail.html", {"job": job, "messages": messages, "error": None})

@app.post("/jobs/{job_id}/status")
def update_job_status(request: Request, job_id: int, status: str = Form(...), csrf: str = Form(...), db: Session = Depends(get_db)):
    user = require_staff(request); verify_csrf(request, csrf)
    job = db.query(Job).filter_by(id=job_id).first()
    if not job: raise HTTPException(404, "Job not found")
    try: transition_job(db, job, status, user["username"])
    except ValueError as exc: raise HTTPException(409, str(exc))
    return redirect(f"/jobs/{job.id}")

@app.post("/jobs/{job_id}/updates")
def draft_update(request: Request, job_id: int, body: str = Form(...), csrf: str = Form(...), db: Session = Depends(get_db)):
    user = require_staff(request); verify_csrf(request, csrf)
    job = db.query(Job).options(joinedload(Job.enquiry)).filter_by(id=job_id).first()
    if not job: raise HTTPException(404, "Job not found")
    if len(body) > 2000: raise HTTPException(422, "Message is too long")
    create_update(db, job, body, user["username"])
    return redirect(f"/jobs/{job.id}")

@app.post("/updates/{message_id}/send")
def send_update(request: Request, message_id: int, csrf: str = Form(...), db: Session = Depends(get_db)):
    user = require_staff(request); verify_csrf(request, csrf)
    msg = db.query(OutboxMessage).filter_by(id=message_id).first()
    if not msg: raise HTTPException(404, "Message not found")
    try: mark_update_sent(db, msg, user["username"])
    except ValueError as exc: raise HTTPException(409, str(exc))
    return redirect(f"/jobs/{msg.job_id}")

@app.get("/export/jobs.csv")
def export_jobs(request: Request, db: Session = Depends(get_db)):
    require_staff(request)
    output = io.StringIO(); writer = csv.writer(output)
    writer.writerow(["job_number", "customer", "email", "vehicle", "description", "status", "created_at"])
    for job in db.query(Job).options(joinedload(Job.enquiry)).all():
        writer.writerow([job.job_number, job.enquiry.customer_name, job.enquiry.email, job.enquiry.vehicle, job.enquiry.description, job.status, job.created_at.isoformat()])
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=workshop-jobs.csv"})

@app.get("/audit", response_class=HTMLResponse)
def audit_page(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    logs = db.query(AuditLog).order_by(desc(AuditLog.created_at)).limit(200).all()
    return render(request, "audit.html", {"logs": logs})
