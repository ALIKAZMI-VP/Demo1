# WhatsApp

There are two ways to use WhatsApp. You can start with the first today.

| | WhatsApp buttons | Connected WhatsApp |
|---|---|---|
| Cost | Free | Meta charges for some messages |
| Setup | None | About an hour, plus waiting for Meta |
| Works on your own computer | Yes | No, needs the software on the internet |
| Who presses Send | You | The software, for booking messages and reminders |
| Customers' messages arrive | On your phone | In the software, under **Messages** |

## The buttons

1. Open **Branches**, edit your branch and enter the **WhatsApp number for customers**.
2. Customers now see a WhatsApp button on your salon page and on their booking.
3. Open an appointment and choose **Send on WhatsApp**. WhatsApp opens with the text ready. Press Send.

## Connect your business number

You need:

- The software running on your own `https` address. See `docs/PUT_ONLINE.md`.
- A Meta Business account. Meta may ask for documents to verify your business.
- **A phone number that is not used in the WhatsApp app.** Use a new SIM for the salon. Keeping a number in the WhatsApp Business app at the same time is only possible through a Meta partner company.
- The address of a web page with your privacy policy. Meta asks for it before your app can go live.
- A payment card at Meta. Check current prices on Meta's own pricing page for WhatsApp before you promise prices to anyone.

Meta changes its pages often, so names may differ a little from these.

### 1. Create the Meta app

1. Open https://developers.facebook.com/apps and create an app for WhatsApp, connected to your business.
2. In WhatsApp Manager, add your phone number and confirm it with the code you receive.
3. Write down the **Phone number ID** and the **WhatsApp Business account ID**. These are long numbers, not your phone number.

### 2. Get a permanent token

1. Open https://business.facebook.com/latest/settings and choose **System users**.
2. Add a system user. Give it full access to your app and to your WhatsApp account.
3. Generate a token for your app that never expires, with the permissions `whatsapp_business_messaging` and `whatsapp_business_management`.
4. Copy it now. Meta shows it once. **Treat it like a password.**

The **App secret** is in the Meta app under **App settings**, **Basic**.

### 3. Connect

1. In the software, sign in as the owner and open **Settings**, then **WhatsApp**.
2. Enter the two IDs, the token and the app secret, and choose **Connect**. The software checks them with WhatsApp.
3. If Meta shows your number as pending, open **Register this number** and choose a 6-digit PIN. Keep the PIN.

### 4. Receive messages

1. Copy the **Callback URL** and **Verify token** from **How to connect** on the same page.
2. In the Meta app open **WhatsApp**, **Configuration**, paste both and save.
3. Under webhook fields, subscribe to **messages**.
4. Switch the Meta app to **Live**. Before that, Meta does not deliver all real messages.
5. Write to your business number from another phone. The message appears under **Messages**.

### 5. Get the messages approved

1. Choose **Send to Meta for approval**.
2. Use **Refresh** until each one says **Ready**. Until then, automatic messages of that kind fail with an explanation.

### 6. Ask people for permission

- Customers: tick **Agreed to appointment messages on WhatsApp** on the customer form only after they said yes. Online, they tick a box themselves.
- Staff: the same on the **Staff** page, with their phone number.

Rules about messages and personal data differ by country. Check which apply to you.

## If you sell this software to other salons

Each salon owner connects their own number and pays Meta directly. Every salon needs its own Meta app, because one app sends all messages to one address and is signed with one secret. If you want one app of your own for all salons, Meta wants you to register as a **Tech Provider**. Then put that app's secret in `WHATSAPP_APP_SECRET`, and owners can leave the app secret empty.

## Problems

| What you see | What to do |
|---|---|
| `WhatsApp refused the access token` | It expired or was removed. Make a new permanent token and paste it. |
| `This phone number ID does not belong to this WhatsApp account ID` | The two IDs are swapped, or from different accounts. |
| Meta says the callback URL could not be validated | Check that the address opens in a browser with `https`, and copy the verify token again. |
| Connected, but no message arrives | Check that `messages` is subscribed and that the Meta app is Live. |
| `The message template is not approved yet` | Wait for Meta, or choose the language in which they were approved. |
| `Meta needs a payment method` | Add a card in WhatsApp Manager. |
| `The saved token can no longer be read` | `DATA_KEY` or `JWT_SECRET` was changed. Paste the token again. |
