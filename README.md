# ClinicCare

![Python](https://img.shields.io/badge/python-3.11-blue)
![Coverage](https://img.shields.io/badge/coverage-99%25-brightgreen)

Appointment, billing and notification system for a small clinic — replaces the paper register.
Built as an SDLC course project: Agile sprints, TDD with mocks, three design patterns, Selenium,
and **Docker** as the self-learned tool.

## Features (5 modules)

| Module | What it does |
|---|---|
| **M1 Patients** | Register, edit and search patients by name or phone |
| **M2 Doctors & Schedules** | Specialisation, consultation fee, weekly working hours, leave days |
| **M3 Appointments** | Shows only free slots; book, reschedule, cancel, complete; double booking is impossible (DB constraint) |
| **M4 Billing** | Invoice created automatically when a visit is completed; standard / insurance co-pay / senior discount; record payment |
| **M5 Notifications** | Confirmation, reschedule and cancellation messages by email or SMS (simulated; see *Notifications* page) |

## Quick start

### Option A — Docker (recommended)

```bash
docker compose up --build              # http://localhost:5000
docker compose exec clinic python -m clinic.seed   # optional demo data
```

The database lives in the named volume `clinic-data`, so it survives `docker compose down` and
image rebuilds (`docker compose down -v` deletes it).

### Option B — local Python 3.11+

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
python -m clinic.seed                  # optional demo data -> data/clinic.db
python -m clinic                       # http://127.0.0.1:5000
```

Environment variables: `CLINIC_DB` (database path, default `data/clinic.db`), `CLINIC_SECRET`
(Flask session key), `HOST`, `PORT`.

## Running the tests

```bash
flake8 clinic tests                                          # style: must be 0 errors
pytest -m "not e2e" --cov=clinic --cov-report=term-missing   # 151 unit + integration tests
pytest -m e2e -v                                             # Selenium test (needs Google Chrome)
```

## Architecture

```
Flask UI  ->  Services  ->  Repository interfaces  ->  SQLite
                 |
                 +-- Observer: NotificationObserver, InvoiceObserver, AuditLogObserver
                 +-- Strategy: StandardPricing, InsurancePricing, SeniorPricing
                 +-- Factory Method: EmailCreator / SmsCreator -> Email/SmsNotification
```

| Path | Contents |
|---|---|
| `clinic/models.py` | Domain entities and business errors (no I/O) |
| `clinic/services/` | Use cases for the five modules |
| `clinic/pricing.py` | Strategy pattern — pricing rules |
| `clinic/notifications.py` | Factory Method pattern — email/SMS |
| `clinic/observers.py` | Observer pattern — reactions to appointment events |
| `clinic/repositories.py`, `clinic/database.py` | Repository interfaces + SQLite implementation |
| `clinic/container.py` | Composition root (wires everything) |
| `clinic/web/` | Flask routes, templates, CSS |
| `tests/unit`, `tests/integration`, `tests/e2e` | pytest, mocks, Selenium |

### Extending it

- **New notification channel**: subclass `Notification` and `NotificationCreator`, decorate the creator with `@register_channel("whatsapp")`.
- **New pricing rule**: subclass `PricingStrategy`, decorate with `@register_strategy`.
- **New reaction to bookings**: implement `AppointmentObserver` and `attach()` it in `container.py`.

No existing class needs to change for any of these.

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for release notes.

## Contributing

Branches: `feature/US<n>-short-name`, `fix/…`, `test/…`, `chore/…`, `docs/…`.
Commits: [Conventional Commits](https://www.conventionalcommits.org/) — e.g. `feat(billing): add senior discount rule`.
Every PR needs passing tests and one approving review.

## Author

Yeasin Arafat — Software Engineering Sessional project.
