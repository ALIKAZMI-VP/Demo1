# SalonSphere software guide

## What works today

| Screen | What it does |
|---|---|
| Sign in | Three doors: salon manager, staff and customer. Stays signed in after a page refresh. |
| My day | For staff: own appointments, customer notes, status, clock in and out |
| Leave (staff) | Ask for leave and see the answer |
| Messages | WhatsApp conversations with customers, with a count of unread ones |
| Dashboard | Today's appointments, their value, money received, low stock, and a setup checklist |
| Appointments | Day calendar by staff member. Book, confirm, check in, complete, reschedule, cancel, record a no-show. |
| Sales | Invoices, split payments, tips, discounts, balances, refunds, printed receipts, end-of-day cash count |
| Customers | Search, contact details, notes, marketing consent, appointments, invoices, memberships and points |
| Services | Category, duration, clean-up time, price, tax |
| Products | Price, tax, stock at each branch, stock history, low-stock warning |
| Staff | Branch, services offered, weekly working hours |
| Memberships | Packages of prepaid services and discount memberships, and who has them |
| Branches | Address, phone, time zone, weekly opening hours |
| Reports | Sales by day, item, staff member and payment method, tax, tips, appointment results, Excel (CSV) download |
| Team logins | Logins for managers, the front desk and staff, and the staff sign-in address |
| Reviews | What customers wrote, and your answers |
| Leave and attendance | Clock in and out, worked hours, leave, and requests to approve |
| Salon page | Description, website, logo and pictures shown to customers |
| Front page | About the software, sign-in options and contact form |
| Super admin | Overview, all salons, and messages from the front page. For the login made with `4-make-admin.bat`. |
| Settings | Tax rates, online booking, emails, list of messages sent, and changing your own password |
| Booking page | For customers: choose services, person and time, and book |
| Find a salon | For customers: search and map |
| My account | For customers: sign up, sign in, appointments, favorites |
| My appointment | For customers, from the link they receive: see, move, cancel or review |

## Booking rules

- Only free times are offered: inside both the branch's opening hours and the staff member's working hours.
- One staff member cannot have two bookings at the same time, even if two people click at the same moment. PostgreSQL itself refuses the second one.
- Clean-up time is kept free after an appointment.
- An appointment can have several services, done one after another by the same person.
- Changing a service's price does not change existing bookings.
- Cancelled and no-show appointments free the time and cannot be reopened.
- Times are stored in UTC and shown in the branch's time zone.

Phone numbers are saved in international form: `0300 1234567` becomes `+923001234567`.

## Online booking and emails

- Online booking is off until the owner turns it on. The page then shows branches, services, prices, staff names and free times to anyone with the link.
- The owner sets how early and how far ahead customers can book, and how late they can still move or cancel.
- "Anyone who is free" picks the free person with the fewest bookings that day.
- If the phone number belongs to a saved customer, the booking is added to that customer. Their saved details are not shown or changed, because a visitor has not proved who they are. A different name is written in the appointment notes.
- To limit misuse, one phone number can have 3 upcoming online bookings, and one internet address can make 10 booking attempts an hour.
- Customers get an email when an appointment is booked, moved or cancelled, and one reminder. Each customer can be switched off on the Customers page.
- There is no reminder when someone books closer to the appointment than the reminder time.
- A failed email is tried again four times over about two and a half hours.
- Changing `JWT_SECRET` stops the links in earlier emails from working.

## WhatsApp

- **WhatsApp buttons** open WhatsApp on your phone or computer with the text already written. They are free and need no setup. You press Send yourself.
- **Connected WhatsApp** needs a Meta account and an internet server. Customers' messages then arrive under **Messages**, and booking messages, reminders and staff alerts go out by themselves. Meta charges for some messages.
- Automatic messages go only to customers who agreed: the box on the customer form, or the box they tick when booking online. Staff also have to agree.
- A customer who writes STOP gets no more automatic messages. START turns them on again.
- You can answer freely for 24 hours after the customer last wrote. That is WhatsApp's rule. After that only the approved messages can be sent.
- The front desk and managers see all conversations. Staff see only customers with an appointment with them in the last 30 or next 90 days.
- Answers begin with the first name of the person who wrote them.
- Photos and files stay at WhatsApp and are loaded when you open them, so older ones stop opening after some time.
- The access token is stored encrypted and never shown again.

## Staff screens

- Staff see their own appointments, notes about those customers (for example allergies), and nothing about sales, reports or other people.
- Customers' phone numbers are hidden from staff unless the owner allows it under **Settings**, **Privacy**.
- Staff can mark an appointment confirmed, arrived, finished or missed. Only the front desk can move or cancel it.
- A leave request does not close the calendar until a manager approves it.

## Memberships, packages and points

- A plan can give prepaid services (for example 5 haircuts), a percentage off services or products, or both.
- Sell a plan under **Sales**, **New sale**. It needs a customer and must be paid in full.
- It starts the same day and counts from the next sale. If the customer still has the same plan, the new one starts when the old one ends.
- At checkout, prepaid services are used automatically. Untick **Prepaid** on the line to charge for it instead.
- With several memberships, the customer gets the highest percentage, not the sum.
- Order of discounts: membership, then a discount you give, then points. Tax is worked out on what is left.
- Changing a plan does not change what customers already bought.
- Points are earned when an invoice is fully paid, on the amount after discounts, without the tip. A refund takes its share of the points back, but never below zero.
- Points work as a discount, so they are not counted as money received. They do not expire.
- Refunding a plan returns the money only. Cancel the plan in the customer's **History**. Voiding its invoice cancels it, unless it has been used.
- Reports count a package when it is sold. Using a prepaid service adds nothing to sales.

Some countries have rules or taxes for prepaid services. Ask your tax adviser.

## Sales rules

- Card, bank transfer and mobile wallet payments are **recorded, not charged**. Take the money on your own terminal or app first. Never type card numbers into SalonSphere.
- Appointments are billed at the booked price. Everything else uses the current price.
- The discount is shared across all items, and tax is calculated after the discount.
- A tax is either added to the price or already included in it. An item can have one tax.
- An unpaid balance needs a customer, so you know who owes it.
- Issued invoices never change. Correct them with a refund, or void them once any payment is refunded.
- A refund returns money only. If a product comes back too, add it on the Products page under Stock.
- Products cannot be sold when there is no stock.
- Reports use the invoice date and show sales before tax. Refunds are shown separately and are not taken off sales.

Tax rates are entered by you. SalonSphere does not check them or file anything with a tax office.

## Customers: search, account and reviews

- Customers search by service, salon, place or distance, day and time, price, rating and "open now". With a day, only places with a free time are shown.
- A customer account works at every salon. It shows all own appointments, past visits and favorite salons.
- When email is set up, customers and new owners must confirm their address before signing in. Recovery links work once, for one hour, and sign out every device.
- If a confirmed email address matches a customer the salon already knows, the account is linked to that customer. A matching phone number alone is not enough.
- Deleting an account removes the login. Each salon keeps its own records of visits and invoices.
- Only a completed visit can be reviewed, with 1 to 5 stars. The review shows the first name and one letter. The salon can answer, but cannot change or remove it.
- The salon can rate a customer after a visit or no-show. **Only that salon sees it.** Customers may still have a right to ask what is stored about them, so write notes you could show them.

## Staff and branches

- A holiday or special day replaces the weekly opening hours. Leave blocks a person's calendar. Appointments that are already booked stay, and you are told how many to move.
- Attendance is recorded with **Clock in** and **Clock out**. Managers can correct it.
- A service can have another price at a branch, or not be offered there.
- Commission is a percentage of the amount before tax, fixed at the moment of sale. A prepaid service counts at its normal price. Selling a plan earns none. Refunds do not reduce it, so check them before you pay commission.

## Not built yet

- Paying or leaving a deposit online. This needs a merchant account with Stripe, PayPal or a local provider.
- SMS messages, and one WhatsApp message to many customers at once
- Gift cards, coupons, referral rewards, automatic membership renewal, marketing campaigns
- Two taxes on one item, tax exemptions, PDF reports, tips distribution
- Suppliers, purchase orders, stock transfers, expiry dates
- Subscriptions that charge salons for using SalonSphere
- Languages other than English, two-step login

`PROJECT_STATUS.md` has the full list by phase.

## How it fits together

    Browser  ->  Frontend (React, port 5173)
    Browser  ->  Backend (FastAPI, port 8000)  ->  PostgreSQL (port 5432)

The browser loads the page from the frontend, and the page then calls the backend. If the backend is down, the page still opens but login fails.

## Folders and files

| Path | Purpose |
|---|---|
| `1-setup.bat`, `2-start.bat`, `3-create-salon.bat`, `4-make-admin.bat` | Set up the database, start the app, register a salon, manage all salons. The first three run the matching `.ps1` file. |
| `.env.example` | Template for `.env`, the settings file |
| `deploy/` | Installer, settings and commands for an internet server |
| `backend/app/main.py` | Application, salon registration and login |
| `backend/app/modules/` | One file per area: sessions, team, dashboard, branches, taxes, services, products, plans, staff, customers, appointments, sales, reports, settings, WhatsApp, own work, online booking, customer accounts, recovery, salon search, profile, reviews, schedule, all salons |
| `backend/app/modules/booking.py`, `billing.py` | Booking rules and invoice arithmetic |
| `backend/app/modules/messages.py` | Email texts, reminders and sending |
| `backend/app/modules/whatsapp*.py` | Conversations, automatic messages, and the connection to Meta |
| `backend/app/guard.py` | Limits, reference numbers and safe headers for every request |
| `backend/app/models.py` | Database tables |
| `backend/app/seed.py` | Countries, currencies, roles and permissions |
| `backend/migrations/` | Database version history (Alembic) |
| `frontend/src/App.tsx` | Menu and page switching |
| `frontend/src/features/` | One file per screen |
| `frontend/src/api.ts` | Calls to the backend, and login renewal |
| `tests/` | Automated tests |

## API

http://localhost:8000/docs lists every function. The addresses start with `/api/v1`: `auth`, `session`, `dashboard`, `branches`, `services`, `staff`, `customers`, `appointments`, `invoices`, `closings`, `products`, `plans`, `customer-plans`, `tax-rates`, `reports`, `team`, `settings`, `profile`, `reviews`, `leave`, `attendance`, `my` (own work), `alerts`, `whatsapp`, `platform`, `account` and `links` (customers), `public` (no login), `tenants`, `audit`.

## Permissions

Staff logins can only open their own work. The table is for the other roles.

| Permission | Owner | Manager | Front desk |
|---|---|---|---|
| View the workspace | Yes | Yes | Yes |
| Manage appointments and customers | Yes | Yes | Yes |
| Make sales, take payments, save the cash count | Yes | Yes | Yes |
| Sell plans, use prepaid services and points | Yes | Yes | Yes |
| Clock in and out, rate customers | Yes | Yes | Yes |
| Leave, holidays, correct attendance, answer reviews | Yes | Yes | No |
| Cancel a plan, add or remove points | Yes | Yes | No |
| Discounts, refunds, voids, changing a saved cash count | Yes | Yes | No |
| Manage branches, services, products, plans, staff and taxes | Yes | Yes | No |
| Reports | Yes | Yes | No |
| Team logins, salon page, online booking, email and WhatsApp settings | Yes | No | No |

The super admin sees names and counts, not a salon's customers or money. Because the super admin can set an owner's password, give this login to nobody else. Each use is written in the audit log.

The audit log records every change, but only the super_admin role can read it (`/api/v1/audit`), as in the original design.

## Settings in .env

| Setting | Meaning |
|---|---|
| `DATABASE_URL` | Database user, password, address, port and name |
| `JWT_SECRET` | Signs login tokens. Keep it private. |
| `JWT_ALGORITHM` | Signing method for login tokens |
| `ACCESS_TOKEN_MINUTES` | How often the login is renewed in the background |
| `REFRESH_TOKEN_DAYS` | How long someone stays signed in without using the app |
| `APP_NAME` | The product name shown everywhere |
| `CONTACT_EMAIL`, `CONTACT_WHATSAPP` | Where messages from the front page go |
| `ENVIRONMENT` | `production` refuses to start with unsafe settings |
| `DATA_KEY` | Encrypts saved WhatsApp tokens. Empty uses `JWT_SECRET`. |
| `WHATSAPP_APP_SECRET` | Only if all salons share one Meta app |
| `COOKIE_SECURE` | Set to `true` when the site uses HTTPS |
| `CORS_ORIGINS` | Web addresses allowed to call the backend |

## On the internet

`docs/PUT_ONLINE.md` installs SalonSphere on an Ubuntu 24.04 server. Compared with your own computer, the server:

- uses HTTPS and secure cookies, with Caddy in front of the backend
- does not let strangers register salons, and hides the API page (`ALLOW_REGISTRATION=false`, `API_DOCS=false`)
- creates its own database password and `JWT_SECRET`
- starts by itself, restarts after a crash and makes a daily backup

Run only one backend process. The login limits, booking limits and email sender are kept in its memory.

Still missing for a large public service: two-step login and outside monitoring.
