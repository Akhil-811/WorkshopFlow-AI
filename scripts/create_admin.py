import getpass
from app.database import Base, engine, SessionLocal
from app.models import User
from app.security import hash_password

Base.metadata.create_all(bind=engine)
db = SessionLocal()
try:
    if db.query(User).filter_by(role="admin").first():
        print("An admin already exists. Use the existing account or add staff through a controlled admin process.")
    else:
        username = input("Admin username: ").strip()
        password = getpass.getpass("Password (12+ characters): ")
        confirm = getpass.getpass("Confirm password: ")
        if not username or password != confirm: raise SystemExit("Username required and passwords must match")
        user = User(username=username, password_hash=hash_password(password), role="admin")
        db.add(user); db.commit(); print("Admin account created.")
finally:
    db.close()
