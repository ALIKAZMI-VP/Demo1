# Testing on a phone, email and WhatsApp

## 1. On your phone, from any network

1. Check that the software works on this computer with `2-start.bat`, then close both windows.
2. Once only: open PowerShell and run `winget install --id Cloudflare.cloudflared`.
3. Double-click `5-test-on-phone.bat`. After a minute it shows an address that ends in `trycloudflare.com`.
4. Open that address on your phone, with Wi-Fi off if you like.

Everything uses your real local database. Anyone with the address can open the pages, so do not share it widely, and close the window when you finish. The address is new each time. It is for testing only, not for customers.

## 2. Email

1. Turn on 2-Step Verification in your Google account, then create an app password at https://myaccount.google.com/apppasswords
2. Put these lines in `.env`. Write the app password without spaces:

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_SECURITY=starttls
SMTP_USER=yourname@gmail.com
SMTP_PASSWORD=your-app-password
SMTP_FROM=yourname@gmail.com
```

3. Start the software again.
4. Sign in as salon owner, open **Settings** and choose **Send test email**. It goes to the email of your login.
5. Send a message with the contact form on the front page. It goes to `CONTACT_EMAIL`.
6. Book an appointment for a customer that has your second email address. The booking email arrives there.

Look in the spam folder too. **Settings**, **Emails sent** shows the reason if a booking email failed.

Use `5-test-on-phone.bat` when you test links inside emails, so that they open on your phone.

## 3. WhatsApp

**Without Meta (free):** open an appointment of a customer with a phone number and choose **Send on WhatsApp**. Press Send in WhatsApp. On the front page, try **Chat on WhatsApp**.

**With Meta's free test number:**

1. Start `5-test-on-phone.bat`. WhatsApp needs its https address.
2. Create an app at https://developers.facebook.com/apps and add WhatsApp. Open **WhatsApp**, **API Setup**.
3. Add your own mobile number as a test recipient and confirm the code.
4. Copy the phone number ID, the WhatsApp Business account ID and a temporary token. The token stops after about a day. Copy the app secret from **App settings**, **Basic**.
5. In the software, open **Settings**, **WhatsApp**, paste them and choose **Connect**.
6. Copy the callback URL and the verify token shown there into **WhatsApp**, **Configuration** in the Meta app, and subscribe to **messages**.
7. From your mobile, write to the test number. The message appears under **Messages**. Answer it there.
8. Choose **Send to Meta for approval**. When a message says **Ready**, book an appointment for a customer with your number who agreed to WhatsApp messages.

If no message arrives, Meta may want the app switched to Live first. The callback URL changes each time you start the test, so paste it again. The button inside approved messages keeps the old test address: connect your real number only after you have your real web address.
