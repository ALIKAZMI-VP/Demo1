import { FormEvent, useState } from "react";
import { api } from "../api";
import { TemplateState, WhatsAppConnection } from "../types";
import { errorText, Notice, useLoad } from "../ui";

const KINDS: Record<string, string> = { booked: "Appointment booked", moved: "New time", cancelled: "Cancelled", reminder: "Reminder", review: "Ask for a review", staff: "Alert to staff" };
const STATES: Record<string, string> = { missing: "Not sent to Meta yet", pending: "Waiting for Meta", approved: "Ready", rejected: "Refused by Meta", paused: "Paused by Meta", disabled: "Switched off by Meta" };

export function WhatsAppSettings({ onChange }: { onChange: () => void }) {
  const { data, error, reload } = useLoad(() => api<WhatsAppConnection>("/whatsapp/connection"), []);
  if (!data) return <section className="panel"><h2>WhatsApp</h2>{error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>}</section>;
  return (
    <section className="panel">
      <h2>WhatsApp</h2>
      <p className="muted">The WhatsApp buttons next to phone numbers always work and are free. Connect your own business number to also get customers' messages here and send booking messages and reminders by themselves.</p>
      <Connection key={String(data.connected)} saved={data} onSaved={async () => { await reload(); onChange(); }} />
      {data.connected && data.enabled && <Templates />}
    </section>
  );
}

function Connection({ saved, onSaved }: { saved: WhatsAppConnection; onSaved: () => Promise<void> }) {
  const [form, setForm] = useState({ phone_number_id: saved.phone_number_id, waba_id: saved.waba_id, token: "", app_secret: "", language: saved.language, enabled: saved.enabled, customer_messages: saved.customer_messages, staff_alerts: saved.staff_alerts });
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState(false);
  const [pin, setPin] = useState("");
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  async function run(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    try { await work(); set({ token: "", app_secret: "" }); setMessage({ text: done, ok: true }); setRemoving(false); await onSaved(); } catch (failure) { setMessage({ text: errorText(failure), ok: false }); }
    setBusy(false);
  }
  return (
    <>
      {saved.connected && <Notice tone={saved.last_error ? "error" : "info"}>{saved.last_error ?? <>Connected to {saved.display_phone}. {saved.last_webhook_at ? `Last heard from WhatsApp on ${new Date(saved.last_webhook_at).toLocaleString("en-GB")}.` : "No message has arrived yet."}</>}</Notice>}
      <details open={!saved.connected || !saved.last_webhook_at}><summary>How to connect</summary><ol className="steps">
        <li>You need a Meta Business account, a WhatsApp Business number and a Meta app. The steps are in <strong>docs/WHATSAPP.md</strong>. Meta charges for some messages.</li>
        <li>Copy the phone number ID, the WhatsApp Business account ID, a permanent access token and the app secret into the form below.</li>
        <li>In the Meta app, open WhatsApp, Configuration, and paste these two. Then subscribe to <strong>messages</strong>.
          <dl className="facts wide"><div><dt>Callback URL</dt><dd><code>{saved.webhook_url}</code></dd></div><div><dt>Verify token</dt><dd><code>{saved.verify_token}</code></dd></div></dl></li>
        <li>Send the message wordings to Meta for approval with the button that appears after connecting.</li></ol></details>
      {!saved.webhook_ready && <Notice tone="info">WhatsApp can only reach this software after it is on the internet with an https address. Until then, use the WhatsApp buttons.</Notice>}
      <form onSubmit={(event: FormEvent) => { event.preventDefault(); void run(() => api("/whatsapp/connection", "PUT", form), "Saved."); }}>
        <div className="columns">
          <label>Phone number ID<input required inputMode="numeric" pattern="[0-9]{5,30}" value={form.phone_number_id} onChange={(e) => set({ phone_number_id: e.target.value })} /></label>
          <label>WhatsApp Business account ID<input required inputMode="numeric" pattern="[0-9]{5,30}" value={form.waba_id} onChange={(e) => set({ waba_id: e.target.value })} /></label>
          <label>Permanent access token<input type="password" autoComplete="off" required={!saved.connected} placeholder={saved.connected ? "Saved. Leave empty to keep it" : ""} value={form.token} onChange={(e) => set({ token: e.target.value })} /></label>
          <label>App secret<input type="password" autoComplete="off" required={saved.needs_app_secret && !saved.has_app_secret} placeholder={saved.has_app_secret ? "Saved. Leave empty to keep it" : ""} value={form.app_secret} onChange={(e) => set({ app_secret: e.target.value })} /></label>
        </div>
        <label>Language of automatic messages<select value={form.language} onChange={(e) => set({ language: e.target.value })}><option value="en">English</option><option value="ur">Urdu</option></select></label>
        <label className="check"><input type="checkbox" checked={form.customer_messages} onChange={(e) => set({ customer_messages: e.target.checked })} />Send booking messages and reminders to customers who agreed</label>
        <label className="check"><input type="checkbox" checked={form.staff_alerts} onChange={(e) => set({ staff_alerts: e.target.checked })} />Tell staff about new, moved and cancelled appointments</label>
        <label className="check"><input type="checkbox" checked={form.enabled} onChange={(e) => set({ enabled: e.target.checked })} />WhatsApp is switched on</label>
        {message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
        <div className="form-actions">{saved.connected && <button type="button" className="danger-outline" onClick={() => setRemoving(true)}>Disconnect</button>}<button disabled={busy}>{busy ? "Checking with WhatsApp…" : saved.connected ? "Save" : "Connect"}</button></div>
      </form>
      {saved.connected && saved.enabled && <details><summary>Register this number</summary><p className="muted">Needed once if Meta shows the number as pending. Choose a 6-digit PIN, or enter the one you already set for two-step verification. Keep it: it is not saved here.</p>
        <form className="points-form" onSubmit={(event) => { event.preventDefault(); void run(() => api("/whatsapp/register", "POST", { pin }), "The number is registered."); }}><label>PIN<input required inputMode="numeric" pattern="[0-9]{6}" maxLength={6} autoComplete="off" value={pin} onChange={(e) => setPin(e.target.value)} /></label><button className="secondary" disabled={busy}>Register</button></form></details>}
      {removing && <div className="confirm"><p>Disconnect WhatsApp? The saved token is deleted. Earlier conversations stay.</p><div className="form-actions"><button className="secondary" onClick={() => setRemoving(false)}>Keep it</button><button className="danger" disabled={busy} onClick={() => run(() => api("/whatsapp/connection", "DELETE"), "Disconnected.")}>Yes, disconnect</button></div></div>}
    </>
  );
}

function Templates() {
  const { data, error, reload } = useLoad(() => api<TemplateState[]>("/whatsapp/templates"), []);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  async function create() {
    setBusy(true);
    setProblem("");
    try { await api("/whatsapp/templates", "POST"); } catch (failure) { setProblem(errorText(failure)); }
    await reload();
    setBusy(false);
  }
  return (
    <div className="spaced"><div className="panel-head"><h2>Automatic messages</h2><div className="actions"><button className="secondary" onClick={() => void reload()}>Refresh</button>{data?.some((item) => item.status === "missing") && <button disabled={busy} onClick={create}>Send to Meta for approval</button>}</div></div>
      <Notice>{error || problem}</Notice>
      {data && <ul className="history lines">{data.map((item) => <li key={item.kind}><div><strong>{KINDS[item.kind]}</strong> <span className={`status ${item.status === "approved" ? "active" : item.status === "rejected" ? "void" : ""}`}>{STATES[item.status] ?? item.status}</span>{item.reason && <small className="low">{item.reason}</small>}<details><summary>Show the text</summary><p className="keep-lines" dir="auto">{item.text}</p></details></div></li>)}</ul>}</div>
  );
}
