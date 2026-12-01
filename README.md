
# WorkshopFlow AI

A local-first workshop operations assistant prototype for automotive repair businesses. It demonstrates an end-to-end workflow for customer enquiries, quote/booking triage, staff approval, job tracking, customer updates and operational reporting.

> **Honest scope:** the default triage engine is deterministic Python logic, not an LLM. It is deliberately safe and reproducible. Optional external automation is exposed through a signed outbound webhook; no customer action is sent automatically. This is a portfolio/demo system, not a production workshop-management replacement.

## Features
- FastAPI backend and responsive browser UI.
- SQLite persistence with SQLAlchemy; PostgreSQL URL can be supplied for deployment.
- Password hashing (PBKDF2-SHA256), signed session cookies, CSRF protection, role-based access (admin/staff).
- Customer enquiry intake, rule-based categorisation and draft recommendation.
- Human approval required before creating a job or sending a customer update.
- Job status lifecycle with validation; idempotency keys on intake.
- Audit log for state-changing actions.
- Dashboard metrics, search and CSV export.
- Documented n8n event contract for a future trusted integration (not connected by default).
- Health/readiness endpoints and automated tests.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
cp .env.example .env
python scripts/create_admin.py
uvicorn app.main:app --reload
```
Open http://127.0.0.1:8000. The admin creation script prompts for credentials; never use the demo credentials in a public deployment.

## Demo workflow
1. Sign in as the admin you created.
2. Create an enquiry with customer name, contact details and a short description.
3. Open the enquiry and review the deterministic triage suggestion.
4. Approve it to create a job. Approval is an explicit staff action.
5. Update the job through the allowed lifecycle: `new -> assessed -> quoted -> approved -> in_progress -> ready_for_collection -> completed`.
6. Record a customer update as a draft, then explicitly send it (the demo stores it in the local outbox; it does not send email/SMS).
7. Review the dashboard and export the job list.

## Configuration
See `.env.example`. Important settings:
- `SECRET_KEY`: generate a long random secret for any shared environment.
- `DATABASE_URL`: defaults to local SQLite.
- `COOKIE_SECURE`: set `true` behind HTTPS.
- 
## Security and operational notes
- Bind to localhost for development. Do not expose the development server directly to the internet.
- Use HTTPS, a managed database, backups, secret management, rate limiting and centralised monitoring before production use.
- Change the secret key and create unique user accounts. The first admin is created through a local CLI script, not a public registration endpoint.
- Customer data in this demo is synthetic. Do not upload real customer, vehicle, payment or insurance data.
- The system does not process card data, make repair-safety decisions, issue final quotes, or automatically message customers.
- Webhook delivery is an explicit action and can fail; inspect the audit log and receiver response.

## Tests

```bash
pytest -q
```

## Architecture

Browser UI -> FastAPI routes -> service layer -> SQLAlchemy models -> SQLite/PostgreSQL.

Enquiry intake -> validation -> deterministic triage -> pending human review -> approved job -> controlled status transitions -> draft customer update -> explicit send/outbox -> audit log.

## Limitations / next steps
- Add integration adapters only after the workshop confirms its existing booking/job-management platform and API contracts.
- Add email/SMS provider integration with verified sender identities and delivery tracking.
- Add LLM-assisted summarisation behind a feature flag, with structured output validation, prompt-injection controls and human approval. The current build intentionally avoids sending customer data to third-party AI services.
- Add migration tooling (Alembic), observability, backup/restore drills, load tests and a formal privacy review before production.

