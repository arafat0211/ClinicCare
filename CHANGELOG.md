# Changelog

All notable changes to ClinicCare. Format based on [Keep a Changelog](https://keepachangelog.com/),
versions follow [Semantic Versioning](https://semver.org/).

## [1.0.0] — Sprint 4 release

### Added
- Patients: register, edit and search by name or phone (US1)
- Doctors: specialisation, fee, weekly hours and leave days (US3)
- Appointments: free-slot search, booking, reschedule, cancel, complete; double booking blocked (US2)
- Billing: invoices with standard/insurance/senior pricing (Strategy)
- Notifications: confirmation/cancellation by email or SMS (Factory Method + Observer)
- Flask web UI, demo seed data, Selenium end-to-end test
- Docker image (multi-stage, non-root, health check) and docker compose with a data volume
