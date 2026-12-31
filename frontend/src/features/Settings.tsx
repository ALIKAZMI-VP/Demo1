import { FormEvent, useState } from "react";
import { api } from "../api";
import { Message, SalonSettings, Session, TaxRate } from "../types";
import { can, Dialog, Empty, errorText, money, moneyStep, Notice, PageHead, SaveForm, Status, useLoad } from "../ui";
import { WhatsAppSettings } from "./WhatsAppSettings";

export function Settings({ session, onChange }: { session: Session; onChange: () => void }) {
  return <><PageHead title="Settings" note={`${session.salon_name} · ${session.currency_code} · ${session.timezone_id}`} />{can(session, "catalog.manage") && <Taxes />}{can(session, "tenant.manage") && <><BookingAndEmail session={session} /><WhatsAppSettings onChange={onChange} /></>}<MyPassword /></>;
}

function Taxes() {
  const { data, error, reload } = useLoad(() => api<TaxRate[]>("/tax-rates"), []);
  const [editing, setEditing] = useState<TaxRate | "new" | null>(null);
  return (
    <section className="panel">
      <div className="panel-head"><h2>Taxes</h2><button onClick={() => setEditing("new")}>Add tax</button></div>
      <Notice>{error}</Notice>
      {!data ? !error && <p className="muted" role="status">Loading…</p> : data.length === 0 ? <Empty title="No taxes">If you charge tax, add it here, then choose it on each service and product.</Empty> : <div className="table-wrap"><table>
        <thead><tr><th>Name</th><th>Rate</th><th>How it is charged</th><th /></tr></thead>
        <tbody>{data.map((rate) => <tr key={rate.id}><td>{rate.name} {!rate.active && <Status value="inactive" />}</td><td>{Number(rate.percent)}%</td><td>{rate.inclusive ? "Already in the price" : "Added to the price"}</td><td className="number"><button className="link" aria-label={`Edit ${rate.name}`} onClick={() => setEditing(rate)}>Edit</button></td></tr>)}</tbody>
      </table></div>}
      {editing && <TaxForm rate={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void reload(); }} />}
    </section>
  );
}

function TaxForm({ rate, onClose, onSaved }: { rate: TaxRate | null; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({ name: rate?.name ?? "", percent: rate ? String(Number(rate.percent)) : "", inclusive: rate?.inclusive ?? false, active: rate?.active ?? true });
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title={rate ? "Edit tax" : "Add tax"} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => api(rate ? `/tax-rates/${rate.id}` : "/tax-rates", rate ? "PUT" : "POST", form)}>
        <div className="columns"><label>Name<input required minLength={2} placeholder="GST" value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>
          <label>Rate (%)<input required type="number" min={0} max={100} step={0.001} value={form.percent} onChange={(e) => set({ percent: e.target.value })} /></label></div>
        <label className="check"><input type="checkbox" checked={form.inclusive} onChange={(e) => set({ inclusive: e.target.checked })} />My prices already include this tax</label>
        <label className="check"><input type="checkbox" checked={form.active} onChange={(e) => set({ active: e.target.checked })} />Charge this tax</label>
        <p className="muted">Changes apply to new sales. Invoices already issued stay the same. Ask your tax adviser which rate applies to you.</p>
      </SaveForm>
    </Dialog>
  );
}

const KINDS: Record<string, string> = { review: "Ask for a review", booked: "Booked", moved: "New time", cancelled: "Cancelled", reminder: "Reminder", alert: "Alert to salon" };
const RESULTS: Record<string, string> = { pending: "Waiting", sent: "Sent", not_sent: "Not sent", failed: "Failed", skipped: "Not needed" };

function BookingAndEmail({ session }: { session: Session }) {
  const settings = useLoad(() => api<SalonSettings>("/settings"), []);
  const messages = useLoad(() => api<Message[]>("/settings/messages"), []);
  if (!settings.data) return <section className="panel">{settings.error ? <Notice>{settings.error}</Notice> : <p className="muted" role="status">Loading…</p>}</section>;
  return (
    <>
      <BookingForm session={session} saved={settings.data} onSaved={settings.reload} />
      <section className="panel">
        <div className="panel-head"><h2>Emails sent</h2><button className="secondary" onClick={() => void messages.reload()}>Refresh</button></div>
        <Notice>{messages.error}</Notice>
        {messages.data?.length === 0 && <Empty title="No messages yet">Emails appear here when customers book, move or cancel.</Empty>}
        {messages.data && messages.data.length > 0 && <div className="table-wrap"><table>
          <thead><tr><th>Time</th><th>Customer</th><th>Message</th><th>To</th><th>Result</th></tr></thead>
          <tbody>{messages.data.map((item) => <tr key={item.id}><td>{item.local_time.replace("T", " ")}</td><td>{item.customer_name}</td><td>{KINDS[item.kind]}</td><td>{item.recipient}</td><td>{RESULTS[item.status]}{item.error && <small>{item.error}</small>}</td></tr>)}</tbody>
        </table></div>}
      </section>
    </>
  );
}

function BookingForm({ session, saved, onSaved }: { session: Session; saved: SalonSettings; onSaved: () => Promise<void> }) {
  const [form, setForm] = useState({
    online_booking: saved.online_booking, listed: saved.listed, guest_booking: saved.guest_booking, staff_see_phones: saved.staff_see_phones, booking_notice_hours: String(saved.booking_notice_hours), booking_window_days: String(saved.booking_window_days),
    change_notice_hours: String(saved.change_notice_hours), customer_emails: saved.customer_emails, reminder_hours: String(saved.reminder_hours), alert_email: saved.alert_email ?? "",
    loyalty_spend: String(Number(saved.loyalty_spend)), point_value: String(Number(saved.point_value)),
  });
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const local = /^https?:\/\/(localhost|127\.0\.0\.1)([:/]|$)/.test(saved.booking_url);
  async function run(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    try { await work(); setMessage({ text: done, ok: true }); } catch (error) { setMessage({ text: errorText(error), ok: false }); }
    setBusy(false);
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    void run(async () => {
      await api("/settings", "PUT", { ...form, booking_notice_hours: Number(form.booking_notice_hours), booking_window_days: Number(form.booking_window_days), change_notice_hours: Number(form.change_notice_hours), reminder_hours: Number(form.reminder_hours) });
      await onSaved();
    }, "Saved.");
  }
  return (
    <section className="panel"><form onSubmit={submit}>
      <h2>Online booking</h2>
      <label className="check"><input type="checkbox" checked={form.online_booking} onChange={(e) => set({ online_booking: e.target.checked })} />Let customers book online</label>
      <label className="check"><input type="checkbox" disabled={!form.online_booking} checked={form.listed} onChange={(e) => set({ listed: e.target.checked })} />Show us in the salon search</label>
      <label className="check"><input type="checkbox" disabled={!form.online_booking} checked={form.guest_booking} onChange={(e) => set({ guest_booking: e.target.checked })} />Allow booking without an account</label>
      <p className="muted">Anyone with the link can see your branches, services, prices, staff names and free times.</p>
      {saved.online_booking && <p>Your booking page: <a href={saved.booking_url} target="_blank" rel="noreferrer">{saved.booking_url}</a></p>}
      {saved.online_booking && local && <Notice tone="info">This link only works on this computer. Customers can use it after the software is hosted on the internet and PUBLIC_URL is set in .env.</Notice>}
      <div className="columns three">
        <label>Book at least this many hours ahead<input required type="number" min={0} max={168} value={form.booking_notice_hours} onChange={(e) => set({ booking_notice_hours: e.target.value })} /></label>
        <label>Book up to this many days ahead<input required type="number" min={1} max={365} value={form.booking_window_days} onChange={(e) => set({ booking_window_days: e.target.value })} /></label>
        <label>Move or cancel until this many hours before<input required type="number" min={0} max={168} value={form.change_notice_hours} onChange={(e) => set({ change_notice_hours: e.target.value })} /></label>
      </div>
      <h2 className="spaced">Emails</h2>
      {!saved.email_ready && <Notice tone="info">Email is not set up, so messages are saved but not sent. See "Set up email" in README.md.</Notice>}
      <label className="check"><input type="checkbox" checked={form.customer_emails} onChange={(e) => set({ customer_emails: e.target.checked })} />Email customers when an appointment is booked, moved or cancelled, and before it starts</label>
      <div className="columns">
        <label>Send the reminder this many hours before (0 = no reminder)<input required type="number" min={0} max={168} value={form.reminder_hours} onChange={(e) => set({ reminder_hours: e.target.value })} /></label>
        <label>Tell this address about online bookings and changes<input type="email" placeholder="Nobody" value={form.alert_email} onChange={(e) => set({ alert_email: e.target.value })} /></label>
      </div>
      <h2 className="spaced">Privacy</h2>
      <label className="check"><input type="checkbox" checked={form.staff_see_phones} onChange={(e) => set({ staff_see_phones: e.target.checked })} />Show customers' phone numbers to staff on their own screens</label>
      <h2 className="spaced">Loyalty points</h2>
      <div className="columns">
        <label>One point for every ({session.currency_code}, 0 = no points)<input required type="number" min={0} step={moneyStep(session)} value={form.loyalty_spend} onChange={(e) => set({ loyalty_spend: e.target.value })} /></label>
        <label>One point is worth ({session.currency_code})<input required type="number" min={0} step={moneyStep(session)} value={form.point_value} onChange={(e) => set({ point_value: e.target.value })} /></label>
      </div>
      {Number(form.loyalty_spend) > 0 && <p className="muted">Spending {money(Number(form.loyalty_spend) * 100, session.currency_code)} gives 100 points, worth {money(Number(form.point_value) * 100, session.currency_code)}. That is {Number(((Number(form.point_value) / Number(form.loyalty_spend)) * 100).toFixed(1))}% back.</p>}
      {message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
      <div className="form-actions">{saved.email_ready && <button type="button" className="secondary" disabled={busy} onClick={() => run(() => api("/settings/test-email", "POST"), "Test email sent to your login address. Check your inbox and spam folder.")}>Send test email</button>}<button disabled={busy}>Save</button></div>
    </form></section>
  );
}

export function MyPassword() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await api("/auth/password", "POST", { current_password: current, new_password: next });
      setCurrent(""); setNext(""); setMessage({ text: "Password changed. Other devices are signed out.", ok: true });
    } catch (error) { setMessage({ text: errorText(error), ok: false }); }
    setBusy(false);
  }
  return (
    <section className="panel narrow"><h2>My password</h2><form onSubmit={submit}>
      <label>Current password<input required type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} /></label>
      <label>New password<input required minLength={12} maxLength={128} type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} /><small>At least 12 characters.</small></label>
      {message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
      <div><button disabled={busy}>Change password</button></div>
    </form></section>
  );
}
