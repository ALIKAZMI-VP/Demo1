# SalonSphere Project Status

## Phase 1 - Foundation

Status: Phase 1 implemented and targeted validation complete.

Completed:
- FastAPI modular monolith
- React and TypeScript PWA-ready frontend shell
- PostgreSQL and SQLAlchemy models
- Alembic migration framework
- Native PostgreSQL local setup
- Tenant and owner registration
- JWT authentication
- Role and permission checks
- Country, currency, and IANA time-zone foundations
- Tenant-scoped API configuration
- Initial audit logging
- API and tenant isolation tests
- Initial Alembic migration
- Frontend production build
- Backend test suite passing
- Alembic migration smoke test passed
- Guided setup, start and salon creation scripts for Windows (no Docker)

- One setting for the product name; can be added to a phone's home screen
- Password recovery and email verification for owners, staff and customers
- Owner sign-up on the web page
- General rate limit, and stricter limits for login, sign-up, email and booking
- All countries, currencies and time zones

Remaining:
- Screens to switch countries and currencies on or off

## Phase 2 - Salon workspace

Status: Core complete.

Completed:
- Sign-in that survives a page refresh (refresh-token rotation, reuse detection, logout)
- Dashboard, branches with opening hours, services, staff with working hours and services
- Audit log for every change to these records
- Automatic upgrade of Phase 1 databases
- Logins for managers and staff
- Salon profile, logo and gallery, holidays and special opening hours
- Branch-specific services and prices
- Staff leave, attendance and commissions
- Separate sign-in pages for managers, staff and customers
- Staff screens: own day, own customers' messages, clock in and out, leave requests with approval

Remaining:
- Shift planning, tips distribution

## Phase 3 - Customer marketplace

Status: Core complete.

Completed: customer accounts, salon search by place, distance, service, day, time, price and rating, map, address search, salon pages, reviews, favorites, online booking, own appointments, booking limits

Remaining: online payment and deposits (need merchant accounts), translated pages

## Phase 4 - Appointments (started early)

Completed:
- Day calendar, free-slot search, multi-service booking, reschedule, status flow, notes
- Double-booking protection with row locks and a PostgreSQL exclusion constraint, with a concurrency test
- WhatsApp: ready-text buttons, inbox, automatic messages in English and Urdu, staff alerts. Tested against a stand-in for Meta's server, not against WhatsApp itself.
- Emails for booking, change, cancellation and reminder, with retries and a message list

Remaining:
- SMS, WhatsApp campaigns, emails in other languages
- Week and month views, drag and drop, recurring and group bookings
- Rooms, chairs and equipment, waitlists, deposits, cancellation fees

## Phase 5 - Billing

Status: Core complete. 136 tests passing in the whole project on PostgreSQL 16; browser run of every screen passing.

Completed:
- Checkout for appointments and walk-ins, invoices, receipts, split payments, balances, tips, discounts
- Tax rates, added or included, with a breakdown on the invoice
- Refunds, partial refunds, voids, end-of-day cash count
- Protection against double charging and overselling, with a concurrency test

Remaining:
- Online payment providers and webhooks (need merchant accounts)
- Several taxes per item, tax dates and exemptions

## Phase 6 - CRM, inventory, memberships and loyalty (started)

Completed: customer profiles, notes, marketing consent, search, appointment and invoice history, products, branch stock, stock history, low-stock warnings, membership plans, prepaid packages, loyalty points

Remaining: suppliers, purchase orders, transfers, expiry, segmentation, gift cards, coupons, referrals, automatic renewal, marketing

## Phase 7 - Reports (started)

Completed: sales, staff, payment and appointment report, CSV export

Also completed: front page with contact form, super admin sign-in, all salons with add, rename, suspend and owner password

Remaining: subscriptions, more admin tools, PDF export, platform reports

## Phase 8 - Production (started)

Completed: Ubuntu 24.04 installer, HTTPS, daily backup and restore, update, login limits by address, start-up check for unsafe settings, request references, body and query limits, readiness check, clean-up of old sign-in records, encrypted WhatsApp tokens, test workflow for GitHub (not run yet). Install, update, backup and restore were tested on Ubuntu 24.04 without systemd and with a local certificate.

Remaining: first installation on a rented server with a real domain, two-step login, outside monitoring

## Not started

Translation of the screens (English only)
