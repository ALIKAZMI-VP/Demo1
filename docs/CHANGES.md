# Changes

## Version 0.9.1

- Find a salon and My bookings on the front page, also on a phone
- `5-test-on-phone.bat` opens the software on a phone from any network. See `docs/TESTING.md`.

## Version 0.9: front page and super admin

- A front page at the main address: about the software, features, sign-in options and a contact form
- Messages from the form are saved, emailed to you, and can be sent on WhatsApp instead
- A separate super admin sign-in without a salon code
- Super admin screens: overview, all salons, messages, own password. Add, rename, suspend and reactivate salons, and set a new password for a locked-out owner.
- **Changed:** `4-make-admin.bat` now creates a separate super admin login. Salon logins that were made admin earlier keep working.

## Version 0.8: WhatsApp, separate sign-in pages and staff screens

- WhatsApp buttons with ready text on appointments, customers, staff, the salon page and bookings. Free, no setup.
- WhatsApp inbox: customers write to your business number, the team answers inside the software
- Automatic WhatsApp messages in English or Urdu: booked, moved, cancelled, reminder, review, and alerts to staff
- Three sign-in pages: salon manager, staff and customer
- Staff logins with their own day, messages, clock in and out, and leave requests
- Managers approve or decline leave
- The product name can be changed with one setting
- The software can be added to a phone's home screen
- The server refuses to start with unsafe settings, stops very slow database queries, limits upload size, gives every error a reference number and removes old sign-in records
- **Changed:** "Tenant slug" is now called "Salon code". The old "Staff" role is now called "Front desk" and can do the same as before.

## Version 0.7.1

- Works with Python 3.14, and still with 3.11, 3.12 and 3.13
- Newer versions of all backend packages

## Version 0.7: customer accounts, salon search, ratings and staff

- Customers sign up, confirm their email, sign in, recover their password and see all their appointments
- Salon search with a map: place, distance, service, day, time, price, rating, open now
- A page for each salon with description, logo, pictures, hours and reviews; favorite salons
- 1 to 5 star reviews by customers, with answers; private customer ratings by the salon
- Owners can sign up and recover their password on the web page
- Holidays and special hours, staff leave, attendance, commissions
- Prices and services that differ by branch
- 242 countries and territories, 149 currencies and all time zones
- One list of all salons, with suspend and reactivate
- A limit on all API calls from one address
- **Changed:** customers now sign in to book. The old way is under Settings, "Allow booking without an account".

## Version 0.6: memberships, packages and loyalty points

- Plans with prepaid services, discounts, or both, sold at checkout
- Prepaid services and member discounts are applied automatically
- Loyalty points, earned on paid invoices and used as a discount
- A list of customers with a plan, including those ending within 30 days
- Memberships, points and their history for each customer

## Version 0.5: ready for the internet

- One command installs SalonSphere on an Ubuntu 24.04 server, with HTTPS, automatic start and daily backups
- Commands on the server to create a salon, change settings, see logs, back up and restore
- Salon registration and the API page are closed on a public server
- Login attempts are also limited for each internet address
- A step-by-step guide: `docs/PUT_ONLINE.md`

Nothing changes on your own computer.

## Version 0.4: online booking and appointment emails

- A public page where customers book by themselves, switched on by the owner
- A private link to see, move or cancel an appointment
- Emails when an appointment is booked, moved or cancelled, and a reminder before it
- Alerts to the salon about online bookings and changes
- A list of messages with their result, and a test email
- Customers can be left out of appointment emails

## Version 0.3: billing, products, reports and team logins

- Take payment from an appointment, or make a sale to a walk-in
- Taxes, discounts, tips, split payments, balances, refunds, voids and printed receipts
- Products with stock at each branch, stock history and low-stock warnings
- End-of-day cash count
- Sales reports and a CSV file for Excel
- Logins for managers and staff, and changing your own password
- Ten wrong passwords in a row block that login for 15 minutes
- The dashboard shows money received instead of the value of completed appointments

## Version 0.2: salon workspace

- Login now opens a workspace with dashboard, appointments, customers, services, staff and branches
- You stay signed in after refreshing the page, and can log out
- The login page remembers your tenant slug and can show the password
- Existing salons get a "Main branch" automatically
- A `.env` without a private `JWT_SECRET` gets one when the backend starts
- Tables are now created only by the database migrations
- Server errors appear on the page instead of looking like a lost connection

# Version 0.1: corrections

## The original problem

"Failed to fetch" appeared because the backend was not answering: it stops at startup when it cannot connect to PostgreSQL. The project also had no step for creating the `demo-salon` login.

## Changes

## Version 0.8: WhatsApp, separate sign-in pages and staff screens

- WhatsApp buttons with ready text on appointments, customers, staff, the salon page and bookings. Free, no setup.
- WhatsApp inbox: customers write to your business number, the team answers inside the software
- Automatic WhatsApp messages in English or Urdu: booked, moved, cancelled, reminder, review, and alerts to staff
- Three sign-in pages: salon manager, staff and customer
- Staff logins with their own day, messages, clock in and out, and leave requests
- Managers approve or decline leave
- The product name can be changed with one setting
- The software can be added to a phone's home screen
- The server refuses to start with unsafe settings, stops very slow database queries, limits upload size, gives every error a reference number and removes old sign-in records
- **Changed:** "Tenant slug" is now called "Salon code". The old "Staff" role is now called "Front desk" and can do the same as before.

| Before | Now |
|---|---|
| Database had to be created by hand | `1-setup.bat` finds PostgreSQL on any drive and creates the user and database |
| No `.env`, and a publicly known `JWT_SECRET` | `.env` is created with a random secret |
| Startup continued after an error, hiding the cause | Startup stops at the first error and says what to do |
| No way to create the first login except the API | `3-create-salon.bat` |
| Page showed "Failed to fetch" | Page says the backend cannot be reached and what to check |
| Invalid login input showed `[object Object]` | Page shows the actual reason |
| Login worked from `localhost` but not `127.0.0.1` | Both work |
| Frontend could move to another port, which the backend blocks | It stays on 5173, or says the port is in use |
| Backend address showed "Not Found" | It shows that the backend is running |
| A `%` in `DATABASE_URL` broke the table update | Works |
| 5 automated tests | 7 automated tests |

## Removed

- `Setup files without docker.txt`, replaced by `README.md`
- Unused `POSTGRES_*` lines in `.env.example`; the app only reads `DATABASE_URL`
- Generated files: `.venv`, `node_modules`, `dist`, caches and `test.db`. They are recreated when needed.

There were no Docker files or settings in the project. All existing API functions, tables, roles and permissions are unchanged.
