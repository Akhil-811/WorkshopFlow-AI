import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base
from app.models import Enquiry, Job, OutboxMessage
from app.services import create_enquiry, approve_enquiry, transition_job, create_update, mark_update_sent

@pytest.fixture
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    yield session
    session.close(); Base.metadata.drop_all(engine)

def sample():
    return {"idempotency_key":"stable-test-key", "customer_name":"Sam Customer", "email":"sam@example.com", "phone":"0400000000", "vehicle":"2018 Toyota", "description":"Need a quote for a dent and panel repair"}

def test_create_enquiry_and_idempotency(db):
    one, created = create_enquiry(db, sample(), "tester")
    two, created_again = create_enquiry(db, sample(), "tester")
    assert created is True and created_again is False
    assert one.id == two.id
    assert one.category == "panel_repair"

def test_approval_creates_one_job(db):
    enquiry, _ = create_enquiry(db, sample(), "tester")
    job = approve_enquiry(db, enquiry, "tester")
    assert job.enquiry_id == enquiry.id
    with pytest.raises(ValueError): approve_enquiry(db, enquiry, "tester")

def test_job_lifecycle_enforced(db):
    enquiry, _ = create_enquiry(db, sample(), "tester")
    job = approve_enquiry(db, enquiry, "tester")
    with pytest.raises(ValueError): transition_job(db, job, "completed", "tester")
    for status in ["assessed", "quoted", "approved", "in_progress", "ready_for_collection", "completed"]:
        transition_job(db, job, status, "tester")
    assert job.status == "completed"

def test_outbox_is_simulated_and_one_way(db):
    enquiry, _ = create_enquiry(db, sample(), "tester")
    job = approve_enquiry(db, enquiry, "tester")
    msg = create_update(db, job, "Your vehicle is ready for collection.", "tester")
    assert msg.status == "draft"
    mark_update_sent(db, msg, "tester")
    assert msg.status == "sent_simulated"
    with pytest.raises(ValueError): mark_update_sent(db, msg, "tester")
