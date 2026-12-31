import { useState } from "react";
import { api } from "../api";
import { MyAppointment, MyDayData, MyLeave } from "../types";
import { addDays, clock, Dialog, Empty, errorText, longDate, Notice, PageHead, SaveForm, Status, useEvery, useLoad, WhatsAppLink } from "../ui";

const ACTIONS: Record<string, string> = { confirmed: "Confirm", checked_in: "Customer is here", completed: "Finished", no_show: "Did not come" };
export const LEAVE_KINDS: Record<string, string> = { annual: "Holiday", sick: "Sick leave", unpaid: "Unpaid leave", other: "Other" };

/** One staff member's own work. */
export function MyDay({ salon }: { salon: string }) {
  const [day, setDay] = useState("");
  const { data, error, reload } = useLoad(() => api<MyDayData>(`/my/day${day ? `?day=${day}` : ""}`), [day]);
  const [problem, setProblem] = useState("");
  const [asking, setAsking] = useState("");
  const [busy, setBusy] = useState(false);
  useEvery(30, reload);
  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setProblem("");
    try { await work(); setAsking(""); await reload(); } catch (failure) { setProblem(errorText(failure)); }
    setBusy(false);
  }
  if (!data) return error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>;
  const shown = day || data.today;
  const left = data.appointments.filter((item) => ["booked", "confirmed", "checked_in"].includes(item.status)).length;
  const setStatus = (item: MyAppointment, status: string) => run(() => api(`/my/appointments/${item.id}/status`, "POST", { status }));
  return (
    <>
      <PageHead title={shown === data.today ? `Hello, ${data.name.split(" ")[0]}` : data.name} note={`${data.branch_name} · ${data.hours ? `you work ${data.hours.opens} – ${data.hours.closes}` : "you are not working this day"}`}>
        <button className={data.clocked_in_since ? "secondary" : ""} disabled={busy} onClick={() => run(() => api("/my/clock", "POST"))}>{data.clocked_in_since ? `Clock out (in since ${clock(data.clocked_in_since)})` : "Clock in"}</button></PageHead>
      <Notice>{problem || error}</Notice>
      <div className="day-bar"><button className="secondary" aria-label="Day before" onClick={() => setDay(addDays(shown, -1))}>‹</button><button className="secondary" disabled={shown === data.today} onClick={() => setDay("")}>Today</button><button className="secondary" aria-label="Next day" onClick={() => setDay(addDays(shown, 1))}>›</button><input type="date" aria-label="Day" value={shown} onChange={(event) => setDay(event.target.value)} /></div>
      <h2>{longDate(shown)} · {left} to do</h2>
      {data.appointments.length === 0 ? <section className="panel"><Empty title="No appointments on this day" /></section> : data.appointments.map((item) => (
        <section className={`panel visit ${item.status}`} key={item.id}>
          <div className="row"><strong className="visit-time">{clock(item.local_start)} – {clock(item.local_end)}</strong><Status value={item.status} /></div>
          <h2>{item.customer_name} <small>{item.visits === 0 ? "First visit" : `${item.visits} earlier ${item.visits === 1 ? "visit" : "visits"}`}</small></h2>
          <p>{item.services.join(", ")}</p>
          {item.customer_notes && <p className="note"><strong>About {item.customer_name.split(" ")[0]}:</strong> {item.customer_notes}</p>}
          {item.notes && <p className="note"><strong>For this visit:</strong> {item.notes}</p>}
          <div className="row">
            {item.chat_id && <a className="button secondary" href={`#messages/${item.chat_id}`}>Messages</a>}
            {item.customer_phone && <><a className="button secondary" href={`tel:${item.customer_phone}`}>Call</a><WhatsAppLink button phone={item.customer_phone} text={`Hello ${item.customer_name}, this is ${data.name} from ${salon}.`} /></>}
            {asking === item.id ? <div className="confirm"><p>Record that {item.customer_name} did not come? This cannot be undone.</p><div className="form-actions"><button className="secondary" onClick={() => setAsking("")}>Keep it</button><button className="danger" disabled={busy} onClick={() => setStatus(item, "no_show")}>Yes, did not come</button></div></div>
              : item.next_statuses.map((status) => <button key={status} className={status === "no_show" ? "danger-outline" : status === "confirmed" ? "secondary" : ""} disabled={busy} onClick={() => (status === "no_show" ? setAsking(item.id) : void setStatus(item, status))}>{ACTIONS[status]}</button>)}
          </div>
        </section>))}
    </>
  );
}

export function MyLeavePage() {
  const { data, error, reload } = useLoad(() => api<MyLeave[]>("/my/leave"), []);
  const [asking, setAsking] = useState(false);
  const [problem, setProblem] = useState("");
  const withdraw = (id: string) => api(`/my/leave/${id}`, "DELETE").then(() => { setProblem(""); return reload(); }, (failure) => setProblem(errorText(failure)));
  return (
    <>
      <PageHead title="My leave" note="Your manager approves or declines each request."><button onClick={() => setAsking(true)}>Ask for leave</button></PageHead>
      <Notice>{error || problem}</Notice>
      <section className="panel">{!data ? !error && <p className="muted" role="status">Loading…</p> : data.length === 0 ? <Empty title="No leave planned" /> : <ul className="history lines">{data.map((row) => (
        <li key={row.id}><div><strong>{row.starts_on === row.ends_on ? row.starts_on : `${row.starts_on} to ${row.ends_on}`}</strong> <Status value={row.status} /><small>{LEAVE_KINDS[row.kind]}{row.note && ` · ${row.note}`}</small></div>
          {row.status === "requested" && <button className="link" onClick={() => withdraw(row.id)}>Withdraw</button>}</li>))}</ul>}</section>
      {asking && <AskForm onClose={() => setAsking(false)} onSaved={() => { setAsking(false); void reload(); }} />}
    </>
  );
}

function AskForm({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({ starts_on: "", ends_on: "", kind: "annual", note: "" });
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title="Ask for leave" onClose={onClose}>
      <SaveForm label="Send request" onCancel={onClose} onDone={onSaved} onSave={() => api("/my/leave", "POST", form)}>
        <div className="columns"><label>First day<input required type="date" value={form.starts_on} onChange={(e) => set({ starts_on: e.target.value, ends_on: e.target.value > form.ends_on ? e.target.value : form.ends_on })} /></label>
          <label>Last day<input required type="date" min={form.starts_on} value={form.ends_on} onChange={(e) => set({ ends_on: e.target.value })} /></label></div>
        <label>Kind<select value={form.kind} onChange={(e) => set({ kind: e.target.value })}>{Object.entries(LEAVE_KINDS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label>Note for your manager<input maxLength={300} value={form.note} onChange={(e) => set({ note: e.target.value })} /></label>
      </SaveForm>
    </Dialog>
  );
}
