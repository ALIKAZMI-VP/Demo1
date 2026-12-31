ROLE:
Act as an expert Business Analyst, SaaS Solution Architect,
Senior Full-Stack Developer, Database Architect, UI/UX Designer,
Security Engineer, QA Engineer, and DevOps Engineer.

PROJECT NAME:
SalonSphere

PROJECT TYPE:
Global Multi-Tenant Salon, Spa & Beauty Management SaaS Platform

TARGET MARKET:
Worldwide - All Countries

PRIMARY OBJECTIVE:
Build a complete, secure, scalable, production-oriented,
cloud-based, multi-tenant Salon & Spa Management SaaS platform.

The application must support:
- Independent salons
- Barbershops
- Beauty parlors
- Spas
- Nail salons
- Wellness centers
- Independent beauty professionals
- Multi-branch salon businesses
- International salon chains

The application must operate globally without requiring
separate source code for individual countries.

Generate real, functional, maintainable source code.

Do not generate mockup-only screens, pseudocode,
or nonfunctional business features.

==================================================
1. APPLICATION PORTALS
==================================================

Develop three integrated application experiences.

A. CUSTOMER MARKETPLACE
Customers can discover salons, compare services,
view availability, book appointments, and pay.

B. SALON BUSINESS PORTAL
Salon owners, managers, receptionists, and staff
can manage daily business operations.

C. SAAS SUPER ADMIN PORTAL
Platform administrators can manage tenants,
subscriptions, payments, security, and operations.

All portals must use shared backend services
with appropriate authentication and authorization.

==================================================
2. RECOMMENDED TECHNOLOGY STACK
==================================================

BACKEND:
- Python 3.13
- FastAPI
- SQLAlchemy 2.x
- Alembic
- Pydantic

FRONTEND:
- React
- TypeScript
- Tailwind CSS
- Responsive PWA

DATABASE:
- PostgreSQL

BACKGROUND PROCESSING:
- Redis
- Celery

AUTHENTICATION:
- Secure JWT access tokens
- Refresh-token rotation
- Role-based access control
- Email password recovery
- Optional multi-factor authentication

MAPS:
- OpenStreetMap-based provider
- Mapbox or Google Maps adapters

PAYMENTS:
- Stripe
- PayPal
- Regional payment gateway adapters

NOTIFICATIONS:
- SMTP/email provider
- SMS provider
- WhatsApp Business integration
- Push notification readiness

TESTING:
- Pytest
- Playwright
- API integration tests

DEPLOYMENT:
- Native local development
- Windows/Linux/macOS process startup
- Environment-based configuration

Use compatible stable package versions.

Prefer free and open-source components for
development and demonstration.

Do not introduce unnecessary paid services.

==================================================
3. ARCHITECTURE
==================================================

Use a modular monolith architecture.

Design the system for future scalability.

Requirements:
- One global application codebase
- Multiple independent tenants
- Multiple branches per tenant
- Multiple countries per tenant
- Tenant-specific configurations
- Shared reusable services
- Secure REST APIs
- Background job processing
- Centralized logging
- Database migrations
- Automated testing
- Modular integration adapters

Avoid premature microservices.

TENANT ISOLATION:
Every tenant-owned record must be associated
with the correct tenant.

Enforce tenant isolation in:
- API authorization
- Database queries
- Background jobs
- File storage
- Reporting
- Notifications
- Search
- Exports
- Audit logs

Never trust tenant_id supplied by a customer request
without verifying authorization.

Prevent cross-tenant data leakage.

==================================================
4. GLOBAL COUNTRY MANAGEMENT
==================================================

Support worldwide operations.

Implement:
- ISO 3166-1 country codes
- Country-specific address formats
- State/province/region management
- City management
- Postal and ZIP codes
- International phone numbers using E.164
- Country activation/deactivation
- Tenant country settings
- Branch country settings
- Local business configurations

Country-specific rules must be configurable.

Do not hardcode US-specific assumptions.

==================================================
5. MULTI-CURRENCY
==================================================

Support ISO 4217 currencies.

Examples:
USD, PKR, AED, GBP, EUR, CAD, AUD.

Features:
- Tenant currency settings
- Branch currency settings
- Currency symbols
- Currency decimal precision
- Localized currency display
- Currency-aware invoices
- Multi-currency payments
- Regional subscription pricing
- Exchange-rate integration readiness

Never use floating-point calculations for money.

Use Decimal or integer minor units.

Never assume USD as the global default.

==================================================
6. MULTI-LANGUAGE
==================================================

Implement internationalization.

Initial language support:
- English
- Urdu
- Arabic
- Spanish
- French

Architecture must support additional languages.

Features:
- Language selection
- Translation dictionaries
- Localized UI labels
- Localized notifications
- Right-to-left layouts
- Locale-aware date formatting
- Locale-aware number formatting

Do not embed translations directly into
business logic.

==================================================
7. TIME ZONE MANAGEMENT
==================================================

Support all IANA time zones.

Requirements:
- Store appointment instants in UTC
- Store branch time-zone identifiers
- Display appointments in branch local time
- Handle daylight saving time
- Support cross-country businesses
- Support local holiday schedules
- Prevent ambiguous booking times

==================================================
8. CUSTOMER REGISTRATION AND AUTHENTICATION
==================================================

Implement:
- Customer registration
- Email verification
- Secure login/logout
- Password recovery through email
- Password reset tokens
- Session management
- Customer profile management
- Communication preferences
- Account deactivation
- Account deletion workflow

Security:
- Secure password hashing
- Rate limiting
- Token expiration
- Single-use reset tokens
- Refresh-token rotation
- Session revocation
- Secure cookie/token handling

==================================================
9. CUSTOMER MARKETPLACE
==================================================

Customers must be able to:

- Search nearby salons
- Search by salon name
- Search by country
- Search by city
- Search by postal code
- Search by service
- Search by price
- Search by rating
- Search by availability
- Search currently open salons
- View salon profiles
- View salon images
- View services and prices
- View business hours
- View customer reviews
- Select preferred staff
- Book appointments
- Pay online
- Manage bookings
- Save favorite salons

LOCATION FEATURES:
- GPS-based current location
- Manual address entry
- Address-to-GPS geocoding
- Interactive map
- Distance calculation
- Search radius: 2, 5, 10 km
- Custom search radius
- Miles/kilometers selection
- Map markers
- Directions integration

Use a provider-independent geolocation service.

==================================================
10. SALON AND BRANCH MANAGEMENT
==================================================

Implement:
- Salon registration
- Salon onboarding
- Business profile
- Salon branding
- Logo management
- Gallery management
- Multiple branches
- Branch addresses
- Branch GPS coordinates
- Business operating hours
- Holidays
- Special opening hours
- Branch contact information
- Branch-specific services
- Branch-specific prices
- Branch-specific staff
- Branch-specific inventory
- Branch-specific reports
- Salon publication controls

==================================================
11. SERVICE MANAGEMENT
==================================================

Implement:
- Service categories
- Service creation
- Service descriptions
- Service duration
- Service pricing
- Service availability
- Staff-service assignments
- Branch-specific services
- Service packages
- Multiple services per booking
- Service buffer times
- Service taxes
- Service discounts
- Service activation/deactivation

==================================================
12. APPOINTMENT BOOKING ENGINE
==================================================

Implement a complete scheduling system.

Features:
- Live available slots
- Staff selection
- Service selection
- Appointment creation
- Appointment confirmation
- Appointment rescheduling
- Appointment cancellation
- Walk-in appointments
- Recurring appointments
- Group bookings
- Multi-service appointments
- Resource scheduling
- Staff calendars
- Waitlists
- No-show management
- Booking deposits
- Cancellation fees
- Appointment notes
- Customer check-in/check-out
- Day/week/month calendar views
- Drag-and-drop appointment editing
- Authorized staff booking management

DOUBLE-BOOKING PREVENTION:
Use database transactions and appropriate
database constraints.

Prevent overlapping bookings for:
- Staff
- Rooms
- Chairs
- Equipment
- Shared resources

Do not rely only on frontend availability checks.

Handle simultaneous booking requests safely.

Test booking concurrency.

==================================================
13. STAFF MANAGEMENT
==================================================

Implement:
- Staff profiles
- Staff roles
- Staff permissions
- Staff schedules
- Shift management
- Attendance tracking
- Leave management
- Staff holidays
- Staff-service assignments
- Staff calendars
- Staff commissions
- Tips distribution
- Staff productivity
- Staff performance reporting
- Employee onboarding/offboarding

Support employees and independent contractors.

==================================================
14. POINT OF SALE
==================================================

Implement:
- POS dashboard
- Service billing
- Product sales
- Combined invoices
- Cash payments
- Card payments
- Online payments
- Split payments
- Tips
- Discounts
- Coupons
- Gift cards
- Refunds
- Partial refunds
- Payment reconciliation
- Digital receipts
- Invoice generation
- End-of-day reconciliation

Use payment provider adapters.

Do not store raw payment card information.

Validate payment webhooks.

==================================================
15. GLOBAL TAX MANAGEMENT
==================================================

Implement configurable:
- VAT
- GST
- Sales tax
- Regional taxes
- Tax exemptions
- Inclusive taxes
- Exclusive taxes
- Multiple tax rates
- Tax-effective dates
- Branch tax settings
- Invoice tax breakdowns

Do not hardcode tax percentages.

==================================================
16. CUSTOMER CRM
==================================================

Implement:
- Customer profiles
- Customer history
- Service history
- Purchase history
- Customer preferences
- Customer notes
- Customer segmentation
- Customer feedback
- Customer retention
- Customer lifetime value
- Birthday campaigns
- Referral programs
- Customer communication preferences

Protect sensitive customer information.

==================================================
17. MEMBERSHIPS AND LOYALTY
==================================================

Implement:
- Membership plans
- Monthly memberships
- Annual memberships
- Prepaid packages
- Package utilization
- Loyalty points
- Reward redemption
- Referral rewards
- Gift cards
- Promotional coupons
- Membership renewals
- Membership cancellation
- Membership reporting

==================================================
18. INVENTORY MANAGEMENT
==================================================

Implement:
- Product catalog
- Product categories
- Suppliers
- Purchase orders
- Stock receiving
- Stock adjustments
- Stock transfers
- Branch inventory
- Low-stock alerts
- Product consumption
- Product expiry tracking
- Inventory valuation
- Inventory reports
- Retail product sales

==================================================
19. NOTIFICATIONS
==================================================

Implement:
- Email notifications
- SMS notifications
- WhatsApp notifications
- Appointment confirmations
- Appointment reminders
- Cancellation notifications
- Rescheduling notifications
- Payment notifications
- Staff notifications
- Waitlist alerts
- Marketing notifications

Requirements:
- Notification templates
- Multilingual messages
- Delivery tracking
- Retry mechanisms
- Provider configuration
- Customer consent
- Opt-out management
- Background processing

Use real provider integrations when configured.

Use clearly identified local development adapters
when credentials are unavailable.

==================================================
20. MARKETING MANAGEMENT
==================================================

Implement:
- Promotions
- Discount campaigns
- Coupon codes
- Referral marketing
- Email campaigns
- SMS campaigns
- Customer segmentation
- Campaign analytics
- Salon reviews
- Public salon listings
- SEO-friendly salon pages
- Booking links
- QR-code booking access

==================================================
21. BUSINESS INTELLIGENCE
==================================================

Provide dashboards and reports.

SALON REPORTS:
- Daily revenue
- Monthly revenue
- Annual revenue
- Revenue by branch
- Revenue by service
- Revenue by employee
- Appointment trends
- Cancellation rates
- No-show rates
- Staff utilization
- Customer retention
- Inventory consumption
- Product sales
- Membership revenue
- Commission reports
- Profitability analysis

SAAS REPORTS:
- Total tenants
- Active tenants
- Trial tenants
- Paid tenants
- Subscription revenue
- MRR
- ARR
- Tenant churn
- Tenant growth
- Subscription plan performance
- Platform usage

Support Excel, CSV, and PDF exports.

==================================================
22. SAAS SUBSCRIPTION MANAGEMENT
==================================================

Implement:
- Subscription plans
- Free trials
- Monthly billing
- Annual billing
- Regional pricing
- Feature-based plans
- Branch-based pricing
- Staff-based pricing
- Plan upgrades
- Plan downgrades
- Subscription renewal
- Subscription cancellation
- Payment failures
- Grace periods
- Tenant suspension
- Tenant reactivation
- Subscription invoices

Plans:
- Starter
- Professional
- Business
- Enterprise

Make pricing configurable.

==================================================
23. SUPER ADMIN PORTAL
==================================================

Implement:
- Tenant management
- Subscription management
- Country management
- Currency management
- Language management
- Feature management
- Tenant activation/suspension
- Platform revenue dashboard
- Tenant usage dashboard
- Security monitoring
- Audit monitoring
- Integration configuration
- Support ticket management
- Platform configuration
- System health dashboard

==================================================
24. SECURITY AND AUDIT
==================================================

Implement:
- Authentication
- Authorization
- Tenant isolation
- Role-based permissions
- Password hashing
- Email password recovery
- MFA readiness
- Secure sessions
- Input validation
- API rate limiting
- Secure file uploads
- Encryption in transit
- Secrets management
- Audit logging
- Security event logging
- Backup support
- Recovery procedures

AUDIT LOG REQUIREMENTS:
Record:
- Tenant
- User
- Action
- Entity
- Entity ID
- Timestamp
- Relevant old values
- Relevant new values
- IP address where appropriate
- Request correlation ID

Audit:
- Booking modifications
- Staff modifications
- Customer modifications
- Service modifications
- Pricing modifications
- Inventory modifications
- Payment status changes
- Subscription changes
- Tenant configuration changes
- Administrative changes

Do not log passwords, payment secrets,
or sensitive authentication tokens.

==================================================
25. PRIVACY AND REGULATORY READINESS
==================================================

Design for applicable regional requirements.

Include:
- Privacy notices
- Consent management
- Data export
- Data deletion workflows
- Retention policies
- Data residency configuration
- Access controls
- Audit trails
- Marketing opt-out
- Payment security

Support compliance assessment for applicable
frameworks such as GDPR and PCI DSS.

Do not claim automatic legal compliance.

==================================================
26. AI FEATURES
==================================================

Design for future AI capabilities:

- Salon recommendations
- Customer recommendations
- Demand forecasting
- Revenue forecasting
- Customer churn prediction
- Staff scheduling recommendations
- Inventory forecasting
- Marketing recommendations
- Customer support chatbot
- Voice-assisted salon discovery

Use modular AI integration interfaces.

Do not require paid AI services for the MVP.

==================================================
27. DATABASE REQUIREMENTS
==================================================

Use PostgreSQL.

Design normalized relational tables.

Include entities such as:

- tenants
- tenant_subscriptions
- subscription_plans
- countries
- currencies
- languages
- time_zones
- regions
- tax_rules
- salons
- branches
- users
- roles
- permissions
- customers
- staff
- staff_schedules
- services
- service_categories
- resources
- appointments
- appointment_services
- payments
- invoices
- products
- inventory
- suppliers
- purchase_orders
- memberships
- loyalty_transactions
- notifications
- reviews
- promotions
- audit_logs
- payment_gateway_configs
- notification_provider_configs

Use:
- Primary keys
- Foreign keys
- Unique constraints
- Appropriate indexes
- Tenant relationships
- Audit timestamps
- Database migrations
- Transaction management

Use geospatial indexing where appropriate.

Prevent tenant cross-references through
authorization and database constraints.

==================================================
28. UI/UX REQUIREMENTS
==================================================

Create a modern, professional SaaS interface.

Requirements:
- Responsive layout
- Mobile-first customer experience
- Desktop-friendly management portals
- Accessible navigation
- Clear dashboards
- Reusable components
- Consistent design system
- Light/dark theme readiness
- Multilingual layouts
- RTL support
- Loading indicators
- Error handling
- Form validation
- Empty states
- Confirmation dialogs

Avoid unnecessary visual complexity.

==================================================
29. API REQUIREMENTS
==================================================

Implement REST APIs.

Requirements:
- OpenAPI documentation
- Request validation
- Response validation
- Pagination
- Filtering
- Sorting
- Authentication
- Authorization
- Tenant isolation
- Consistent error responses
- Idempotency for sensitive operations
- API versioning strategy

==================================================
30. TESTING REQUIREMENTS
==================================================

Implement automated tests.

Include:
- Unit tests
- Integration tests
- API tests
- Authentication tests
- Authorization tests
- Tenant isolation tests
- Booking concurrency tests
- Payment webhook tests
- Subscription tests
- Notification tests
- Time-zone tests
- Currency tests
- Localization tests
- Critical UI tests

Do not mark features complete without
relevant passing tests.

==================================================
31. DEPLOYMENT
==================================================

Provide:
- Native PostgreSQL configuration
- Native backend and frontend startup scripts
- Environment configuration
- Database migrations
- Startup scripts
- Health checks
- Logging
- Backup instructions
- Deployment documentation
- Production configuration guidance

Support local development first.

Avoid mandatory paid infrastructure
during initial development.

==================================================
32. DEVELOPMENT PHASES
==================================================

PHASE 1:
Project foundation, database, authentication,
tenant isolation, global configuration,
roles, permissions, and initial audit logging.

PHASE 2:
Salon onboarding, branches, services,
staff management, and business settings.

PHASE 3:
Customer marketplace, geolocation,
geocoding, maps, and salon discovery.

PHASE 4:
Appointment scheduling, calendars,
availability, concurrency protection,
and booking notifications.

PHASE 5:
POS, payments, invoices, taxes,
refunds, and reconciliation.

PHASE 6:
CRM, inventory, memberships,
loyalty, and marketing.

PHASE 7:
SaaS subscriptions, super admin,
reporting, and analytics.

PHASE 8:
Advanced integrations, AI readiness,
security hardening, regression testing,
and production deployment.

==================================================
33. TOKEN AND CREDIT OPTIMIZATION
==================================================

IMPORTANT:
Minimize unnecessary AI token consumption.

Rules:

1. Inspect the existing repository first.
2. Read only files relevant to the task.
3. Never regenerate unchanged files.
4. Never repeat the entire specification.
5. Avoid duplicate implementations.
6. Reuse existing components.
7. Prefer targeted file modifications.
8. Do not output entire source files in chat.
9. Write code directly into project files.
10. Keep explanations concise.
11. Avoid unnecessary documentation.
12. Avoid premature abstractions.
13. Do not introduce unnecessary dependencies.
14. Do not create microservices initially.
15. Maintain PROJECT_STATUS.md.
16. Update completed modules after implementation.
17. Run targeted tests during development.
18. Run regression tests at milestones.
19. Do not repeat already answered questions.
20. Do not rebuild working modules.
21. Do not generate multiple alternatives unnecessarily.
22. Report blockers clearly.
23. Preserve existing functionality.
24. Keep source code clean and maintainable.
25. Never sacrifice security for token savings.

==================================================
34. CODING RULES
==================================================

- Generate working source code.
- Use clean architecture principles pragmatically.
- Follow consistent naming conventions.
- Use type hints.
- Validate inputs.
- Handle errors.
- Use database transactions.
- Avoid hardcoded secrets.
- Avoid hardcoded countries.
- Avoid hardcoded currencies.
- Avoid hardcoded tax rates.
- Avoid hardcoded time zones.
- Keep business logic separate from API routes.
- Keep integrations behind reusable interfaces.
- Use environment variables.
- Write relevant automated tests.
- Maintain database migrations.
- Preserve backward compatibility where practical.

==================================================
35. REQUIRED PROJECT FILES
==================================================

Create and maintain:

README.md
PROJECT_STATUS.md
.env.example
backend/
frontend/
tests/
migrations/

Organize backend modules by business domain.

Organize frontend components by feature.

Do not create unnecessary files.

==================================================
==================================================

After completing each development task,
respond only with:

MODULE:
Name of completed module.

IMPLEMENTED:
Short description.

FILES:
Created or modified file paths.

TESTS:
Tests executed and results.

BLOCKERS:
Any unresolved issues.

NEXT:
Next recommended module.

Maximum response length: 150 words.

Do not print source code unless requested.

==================================================
37. INITIAL EXECUTION INSTRUCTIONS
==================================================

Start by inspecting the existing repository.

If the repository is empty:

1. Create the project structure.
2. Configure the backend.
3. Configure the frontend.
4. Configure PostgreSQL.
5. Configure Alembic migrations.
6. Configure native application startup.
7. Implement global country/currency/time-zone
   configuration foundations.
8. Implement authentication.
9. Implement tenant registration.
10. Implement tenant isolation.
11. Implement roles and permissions.
12. Implement initial audit logging.
13. Create relevant automated tests.
14. Create PROJECT_STATUS.md.
15. Provide local startup instructions.

Do not attempt to generate the entire
application in a single response.

Complete Phase 1 first.

After Phase 1:
- Run relevant tests.
- Update PROJECT_STATUS.md.
- Report completed functionality.
- Identify remaining blockers.
- Recommend Phase 2.

Proceed module by module until the
complete platform is implemented.

FINAL GOAL:
Deliver a complete, secure, globally configurable,
multi-tenant Salon & Spa Management SaaS platform
with customer marketplace, salon management,
booking, POS, CRM, inventory, subscriptions,
notifications, reporting, and administration.

The solution must be maintainable, extensible,
testable, and suitable for commercial SaaS deployment.