# Put SalonSphere online

This guide takes you from nothing to a private web address such as `https://book.yoursalon.com`, with a secure (HTTPS) connection, automatic start and daily backups. Docker is not used.

You need to buy two things yourself: a **domain name** and a **server**. Both are paid, usually yearly for the domain and monthly for the server. Compare current prices on the sellers' own pages.

## 1. Buy a domain name

Buy it from any domain seller, for example `yoursalon.com`. This guide uses `book.yoursalon.com`. Use your own name wherever you see it.

## 2. Rent a server

Look for a "VPS", "cloud server" or "droplet" with:

| Setting | Choose |
|---|---|
| System | **Ubuntu 24.04 LTS** (the installer stops on anything else) |
| Memory | 2 GB or more |
| Disk | 25 GB or more |
| Location | Close to your customers |
| Use | Only for SalonSphere, with nothing else installed |

**Ask about email before you pay.** SalonSphere needs outgoing port 587 (or 465) to send email, and some companies block it. When this was written in December 2026, DigitalOcean blocked both, while Vultr blocked neither. Rules change, so check the seller's help pages. If the ports are blocked, use a mail service that also accepts port 2525.

Write down the server's **IP address** and its **root password**.

## 3. Point the domain at the server

In your domain seller's DNS page, add one record:

| Type | Name | Value |
|---|---|---|
| A | `book` | your server's IP address |

This can take from a few minutes to a few hours. In PowerShell, `nslookup book.yoursalon.com` shows your server's IP address when it is ready. **Wait for this before step 5**, because HTTPS needs it.

## 4. Copy SalonSphere to the server

In PowerShell on your computer, in the folder that has the zip file. Replace `1.2.3.4` with your server's IP address:

```powershell
scp SaloonMS-fixed.zip root@1.2.3.4:/root/
ssh root@1.2.3.4
```

Type `yes` if asked about the fingerprint, then the root password. Nothing shows while you type it. You are now working **on the server**.

## 5. Install

On the server:

```bash
apt update && apt install -y unzip
rm -rf SaloonMS && unzip -q SaloonMS-fixed.zip && cd SaloonMS
sudo bash deploy/install.sh book.yoursalon.com
```

This takes several minutes. At the end it says `SalonSphere is running at https://book.yoursalon.com`. If it stops with an error, fix what it says and run the last line again.

## 6. Create your salon

```bash
sudo salonsphere create-salon
```

Answer the questions, then open `https://book.yoursalon.com` in your browser and sign in.

The server starts empty. Test data on your own computer is not copied.

## 7. Turn on email

```bash
sudo salonsphere settings
```

Fill in the `SMTP_` lines as described under "Set up email" in `README.md`. Save with `Ctrl+O`, `Enter`, then leave with `Ctrl+X`. SalonSphere restarts by itself. Then use **Settings > Send test email** in SalonSphere.

## 8. Turn on online booking

In SalonSphere, open **Settings**, tick **Let customers book online** and save. Your customers can now search on `https://book.yoursalon.com/find`, or open your page directly: `https://book.yoursalon.com/salon/` followed by your salon code. Try it on your phone first.

To let other owners sign up on your site, run `sudo salonsphere settings` and set `ALLOW_REGISTRATION=true`. Do this only after email works. To manage all salons, run `sudo salonsphere make-admin`, then sign in at `https://book.yoursalon.com/login/admin`.

## 9. Connect WhatsApp

Now that you have an `https` address, follow `docs/WHATSAPP.md`.

## Looking after it

| Command on the server | What it does |
|---|---|
| `sudo salonsphere status` | Is it running? |
| `sudo salonsphere logs` | Recent messages and errors |
| `sudo salonsphere restart` | Restart |
| `sudo salonsphere backup` | Save a copy of the data now |
| `sudo salonsphere restore FILE` | Replace all data with a backup |

**Backups** are made every night and kept for 14 days in `/var/backups/salonsphere` on the server. If the server is lost, those are lost too, so **copy one to your computer every week**. In PowerShell on your computer:

```powershell
scp "root@1.2.3.4:/var/backups/salonsphere/*.dump" .
```

These files contain your customers' details, so keep them private.

**Updating SalonSphere:** copy the new zip as in step 4, then on the server:

```bash
cd /root && rm -rf SaloonMS && unzip -q SaloonMS-fixed.zip && cd SaloonMS
sudo bash deploy/install.sh
```

It makes a backup first and keeps your settings and data. SalonSphere is unavailable for a short time.

**Updating the server:** once a month, run `apt update && apt upgrade -y`, then `reboot`.

## Keep it safe

- Use a long, unique root password. SSH keys are safer; your server company's help pages explain them.
- The server refuses to start with unsafe settings, such as a weak secret or no HTTPS. `sudo salonsphere logs` says which one.
- A monitoring service can check `https://book.yoursalon.com/api/v1/public/regions`. On the server itself, `/health/ready` also checks the database.
- Give each team member their own login, and switch it off when they leave.
- You are responsible for your customers' data. Check which privacy and tax rules apply to your business.

## Problems

| What you see | What to do |
|---|---|
| Browser says the site cannot be reached | Check `nslookup` (step 3) and `sudo salonsphere status`. Some server companies have their own firewall page: allow ports 80 and 443. |
| Browser warns that the connection is not secure | The certificate is not ready. Check the DNS record, then run `sudo systemctl restart caddy` and wait a minute. |
| Page opens but login says it cannot reach the backend, or shows error 502 | `sudo salonsphere logs` shows the reason |
| Test email cannot connect | The server company probably blocks the port. See step 2. |
