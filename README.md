# SalonSphere: how to run it

SalonSphere is a salon management system for many salons in one installation. This version contains the salon workspace: dashboard, appointments, sales, customers, services, products, staff, branches, reports and team logins, plus everything customers need: salon search with a map, their own login, online booking, reviews and emails. See `docs/SOFTWARE_GUIDE.md` for what is inside and what is not built yet, and `docs/CHANGES.md` for what was corrected.

It runs directly on Windows. **Docker is not used.**

## What you need

| Software | Version | Check in PowerShell |
|---|---|---|
| Python | 3.11 to 3.14 | `python --version` |
| Node.js | LTS, 20 or newer | `node --version` |
| PostgreSQL | Installed and running on port 5432 | `Get-Service *postgres*` |

You also need an internet connection the first time, to download packages.

## First run

Extract the whole zip to a **new folder** first. Do not run files from inside the zip.

### Upgrading from an earlier version

1. Close the old backend and frontend windows.
2. Back up your data if it matters to you (see "Back up your data" below).
3. Copy `.env` from the old folder into this one, then run `2-start.bat`. You can skip steps 1 and 3 below.

Your salon and login carry over. The database tables are updated the first time the backend starts, and after that the old folder can no longer use this database.

### New installation

1. **Double-click `1-setup.bat`.** It creates `.env`, then the `salonsphere` user and database. It asks for your PostgreSQL admin (`postgres`) password, which is used once and not saved.
2. **Double-click `2-start.bat`.** Two windows open. Wait until the backend window shows `Application startup complete`, and keep both open. The first start takes a few minutes.
3. **Double-click `3-create-salon.bat`.** Enter your salon and owner details and choose a login password of 12 or more characters.
4. **Open http://localhost:5173** and choose **Salon manager** and sign in with the salon code, email and password from step 3.

Owners can also sign up on the web page: open http://localhost:5173 and choose **Create your salon**.

## Pages

| Address | For |
|---|---|
| http://localhost:5173 | Front page: about the software, sign-in options, contact form |
| http://localhost:5173/login | Choose who is signing in |
| http://localhost:5173/login/admin | Super admin: manages all salons |
| http://localhost:5173/login/manager | Owners, managers and the front desk |
| http://localhost:5173/login/staff | Staff: own appointments, messages, attendance and leave |
| http://localhost:5173/login/customer | Customers |
| http://localhost:5173/find | Customers: search salons and book |
| http://localhost:5173/account | Customers: sign in, sign up, own appointments |
| http://localhost:5173/signup | New salon owners |

## Set up your salon

Do this once, in this order:

1. **Branches:** check the opening hours. Every salon starts with "Main branch", open 09:00 to 21:00 every day. Set the position on the map, so customers can find you by distance. Add holidays with **Holidays and special hours**.
2. **Services:** add what you offer, with duration and price.
3. **Staff:** add each person, the services they offer and their working hours.
4. **Settings:** if you charge tax, add it here, then choose it on each service and product.
5. **Products:** add what you sell, then use **Stock** to enter how many you have.
6. **Memberships:** if you sell packages or memberships, add them here. Turn on loyalty points under **Settings**.
7. **Team logins:** give each person their own login. **Staff** see only their own work, **Front desk** sees all appointments and sales, **Manager** runs the salon. The page shows the staff sign-in address to share.
8. **WhatsApp:** under **Branches**, enter the WhatsApp number customers may write to. To get messages inside the software, follow `docs/WHATSAPP.md`.
9. **Appointments:** click a free time in the calendar, or **New appointment**. You can add a new customer while booking.

If Windows shows a security warning for a `.bat` file, choose **More info**, then **Run anyway**.

## Change to another Python version

The first start puts Python packages in the `.venv` folder, and they only fit the version that created it. After installing another Python:

1. Close SalonSphere.
2. Delete the `.venv` folder in this folder. Your data and `.env` are not in it.
3. Check that `python --version` shows the version you want.
4. Run `2-start.bat`. It creates the folder again.

## Every day

1. Double-click `2-start.bat`, then open http://localhost:5173.
2. When a customer arrives, open the appointment and choose **Check in**. Afterwards choose **Take payment**.
3. For customers without an appointment, use **Sales**, then **New sale**.
4. At the end of the day, open **Sales**, then **Cash count**.

To stop, press `Ctrl+C` in both windows.

## Manage many salons

Each salon has its own logins and data. To manage all of them, see "Super admin" below.

## Set up email

Without this, SalonSphere saves appointment messages but does not send them, new accounts work without confirming the address, and **password recovery links only appear in the backend window**.

1. Open `.env` in Notepad and add these lines, using your own mail account. If the lines are already there, change them instead.

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USER=yourname@gmail.com
SMTP_PASSWORD=your-app-password
SMTP_FROM=yourname@gmail.com
```

2. For Gmail, turn on 2-Step Verification in your Google account and create an **app password**. Your normal Gmail password will not work. For another provider, ask them for the SMTP server, port and security type. Use `SMTP_SECURITY=ssl` for port 465.
3. Close the backend window and run `2-start.bat` again.
4. In SalonSphere, open **Settings** and choose **Send test email**.

Keep `.env` private, because it holds this password. Emails and reminders are only sent while the backend is running. If the computer was off, a due reminder goes out when it starts again, as long as the appointment has not begun.

## Online booking

Open **Settings**, tick **Let customers book online** and save. Your salon then appears in the search and has its own page: `http://localhost:5173/salon/` followed by your salon code. Fill it in under **Salon page**.

Customers sign in to book. To let people book without an account, tick **Allow booking without an account**.

**On your own computer this link only works for you.** For customers to use it, SalonSphere must run on a server on the internet. **`docs/PUT_ONLINE.md` explains this step by step.**

## Three different passwords

| Password | Used for |
|---|---|
| PostgreSQL admin (`postgres`) | Only for `1-setup.bat` |
| Database user (`salonsphere`) | Used by the app; stored in `.env` |
| SalonSphere login | Signing in on the web page |

## Addresses

| Address | What it is |
|---|---|
| http://localhost:5173 | The application |
| http://localhost:8000/health | Shows `{"status":"ok"}` when the backend is running |
| http://localhost:8000/docs | List of API functions, which you can try there |

## Problems and fixes

| Message | What to do |
|---|---|
| `Cannot reach the backend` or `Failed to fetch` | The backend is not running. Look for an error in its window, then run `2-start.bat` again. |
| `The salon code, email or password is not correct` | Check the salon code, email and password. If you have no salon yet, run `3-create-salon.bat`. |
| `password authentication failed for user "postgres"` | Wrong PostgreSQL admin password. Try again. |
| `password authentication failed for user "salonsphere"` | Normal once during first setup. Otherwise the password in `.env` does not match the database: run `1-setup.bat`. |
| `connection refused` on port 5432 | Start the PostgreSQL service in `services.msc`. |
| `psql.exe was not found` | Run `powershell -ExecutionPolicy Bypass -File .\setup-database.ps1 -PsqlPath "D:\path\to\psql.exe"` |
| `Port 8000 is already in use` or `Port 5173 is already in use` | Close the older backend or frontend window. |
| `Something went wrong on the server. Reference: …` | The backend window shows the actual error next to the same reference. |
| `Too many failed attempts` | Wait 15 minutes, or restart the backend. |
| `Check the customer in before taking payment` | Open the appointment and choose **Check in** first. |
| My salon is not in the search | Online booking must be on, and a staff member must offer an active service. For a distance search, the branch needs a position on the map. |
| No recovery email arrives | Email must be set up. On your own computer the link is shown in the backend window. |
| Messages show **Not sent** | Email was not set up at that moment. See "Set up email". Old messages are not sent later. |
| Messages show **Failed** | The reason is shown under it. Use **Send test email** in Settings after fixing it. |
| `Plans must be paid in full` | Take the whole payment, or sell the plan separately from the other items. |
| No free time shown when booking | Check the staff member's working hours and the branch opening hours for that day. |
| `This salon code is already taken` | That salon is already created. Sign in, or choose another code. |
| `Your login is not connected to a staff member yet` | Open **Team logins**, edit the login and choose whose appointments are theirs. |
| `WhatsApp is not connected` | See `docs/WHATSAPP.md`. The green WhatsApp buttons work without it. |

If PostgreSQL uses another port, or you want a different database password, edit `DATABASE_URL` in `.env`, then run `1-setup.bat`. Special characters in the password must be URL-encoded, for example `@` becomes `%40`.

## Back up your data

All data is in the PostgreSQL database `salonsphere`, not in this folder. Change the path to match your PostgreSQL:

```powershell
& "D:\Program Files\PostgreSQL\19\bin\pg_dump.exe" -U salonsphere -h localhost -F c -f salonsphere.backup salonsphere
```

## Test on a phone, email and WhatsApp

See `docs/TESTING.md`.

## Super admin

Double-click `4-make-admin.bat` and enter your name, email and a password. Then sign in at http://localhost:5173/login/admin. No salon code is needed. You can see all salons, add one, rename it, suspend it, set a new password for an owner who is locked out, and read the messages from the front page. Run the same file again if you forget the password.

## Front page and contact form

Visitors' messages are always saved under **Messages** in the super admin screens. They are also emailed to `CONTACT_EMAIL` once email is set up (see "Set up email"). The WhatsApp buttons use `CONTACT_WHATSAPP`. Both are in `.env`; without them the software uses the built-in address and number.

## Change the product name

Set `APP_NAME` in `.env`, for example `APP_NAME=SaloonHug`, then restart with `2-start.bat`. The menu, sign-in pages, page titles and emails use it. On a server, change it with `sudo salonsphere settings` and run the installer again.

## Map and address search

The map and the address search use the free OpenStreetMap services, so they need an internet connection. They are meant for light use. For a busy public site, set `GEOCODER_URL`, and `VITE_TILE_URL` when building, to a provider you have an agreement with.

## For developers

Run the tests after the first start. They use a separate SQLite file, not your real database. Six tests need PostgreSQL and are skipped unless `TEST_DATABASE_URL` names an empty test database. **The tests delete everything in the database they use, so never point it at your real one.**

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest tests -q
cd frontend
npm.cmd run build
```
#   D e m o 1  
 