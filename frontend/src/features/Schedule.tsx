import { useState } from "react";
import { api } from "../api";
import { Attendance, Branch, Leave, Session, Staff } from "../types";
import { addDays, can, clock, Dialog, Empty, errorText, Notice, PageHead, SaveForm, Status, todayIn, useLoad } from "../ui";
import { LEAVE_KINDS as KINDS } from "./MyDay";

const hours = (minutes: number) => `${Math.floor(minutes / 60)} h ${String(minutes % 60).padStart(2, "0")} min`;

export function Schedule({ session, branch, onDecided }: { session: Session; branch: Branch; onDecided: () => void }) {
  const manage = can(session, "catalog.manage");
  const staff = useLoad(() => api<Staff[]>("/staff"), []);
  const leave = useLoad(() => api<Leave[]>("/leave"), []);
  const today = todayIn(branch.timezone_id);
  const [start, setStart] = useState(addDays(today, -6));
  const [end, setEnd] = useState(today);
  const records = useLoad(async () => (start && end ? api<Attendance[]>(`/attendance?branch_id=${branch.id}&start=${start}&end=${end}`) : []), [branch.id, start, end]);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Attendance | null>(null);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const team = (staff.data ?? []).filter((person) => person.active && person.branch_id === branch.id);
  const totals = new Map<string, number>();
  for (const row of records.data ?? []) totals.set(row.staff_name, (totals.get(row.staff_name) ?? 0) + (row.minutes ?? 0));
  const inNow = (id: string) => records.data?.find((row) => row.staff_id === id && !row.local_out);

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setMessage(null);
    try { await work(); } catch (failure) { setMessage({ text: errorText(failure), ok: false }); }
    setBusy(false);
  }
  const waiting = (leave.data ?? []).filter((row) => row.status === "requested");
  const decide = (row: Leave, approve: boolean) => run(async () => {
    const { affected } = await api<{ affected: number }>(`/leave/${row.id}/decision`, "POST", { approve });
    await leave.reload();
    onDecided();
    if (affected) setMessage({ ok: false, text: `Approved. ${affected} booked appointments of ${row.staff_name} fall in this period. Move or cancel them in the calendar.` });
  });
  return (
    <>
      <PageHead title="Leave and attendance" note={`${branch.name} · times in ${branch.timezone_id}`}>{manage && <button disabled={!staff.data?.length} onClick={() => setAdding(true)}>Add leave</button>}</PageHead>
      <Notice>{staff.error || leave.error || records.error}</Notice>
      {message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
      {manage && waiting.length > 0 && <section className="panel"><h2>Leave requests</h2><ul className="history lines">{waiting.map((row) => (
        <li key={row.id}><div><strong>{row.staff_name}</strong> {row.starts_on === row.ends_on ? row.starts_on : `${row.starts_on} to ${row.ends_on}`}<small>{KINDS[row.kind]}{row.note && ` · ${row.note}`}</small></div>
          <div className="actions"><button className="secondary" disabled={busy} aria-label={`Decline leave of ${row.staff_name} from ${row.starts_on}`} onClick={() => decide(row, false)}>Decline</button><button disabled={busy} aria-label={`Approve leave of ${row.staff_name} from ${row.starts_on}`} onClick={() => decide(row, true)}>Approve</button></div></li>))}</ul></section>}
      <section className="panel"><h2>Clock in and out</h2>
        {!staff.data ? null : team.length === 0 ? <Empty title="No staff at this branch" /> : <ul className="history lines">{team.map((person) => { const row = inNow(person.id); return (
          <li key={person.id}><div><strong>{person.full_name}</strong><small>{row ? `In since ${row.local_in.replace("T", " ")}` : "Not clocked in"}</small></div>
            <button className={row ? "secondary" : ""} aria-label={`Clock ${row ? "out" : "in"} ${person.full_name}`} disabled={busy} onClick={() => run(async () => { await api("/attendance/clock", "POST", { staff_id: person.id }); await records.reload(); })}>{row ? "Clock out" : "Clock in"}</button></li>); })}</ul>}
      </section>
      <section className="panel"><h2>Attendance</h2>
        <div className="day-bar"><label>From<input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label><label>To<input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></label></div>
        {!records.data ? null : records.data.length === 0 ? <Empty title="Nothing recorded in this period" /> : <>
          <p>{[...totals].map(([name, minutes]) => `${name}: ${hours(minutes)}`).join(" · ")}</p>
          <div className="table-wrap"><table><thead><tr><th>Name</th><th>Day</th><th>In</th><th>Out</th><th className="number">Worked</th><th /></tr></thead><tbody>{records.data.map((row) => (
            <tr key={row.id}><td>{row.staff_name}<small>{row.note}</small></td><td>{row.local_in.slice(0, 10)}</td><td>{clock(row.local_in)}</td><td>{row.local_out ? clock(row.local_out) : "–"}</td><td className="number">{row.minutes === null ? "–" : hours(row.minutes)}</td>
              <td className="number">{manage && <button className="link" aria-label={`Correct ${row.staff_name} on ${row.local_in.slice(0, 10)}`} onClick={() => setEditing(row)}>Correct</button>}</td></tr>))}</tbody></table></div></>}
      </section>
      <section className="panel"><h2>Leave</h2>
        {!leave.data ? null : leave.data.length === 0 ? <Empty title="No leave planned" /> : <ul className="history lines">{leave.data.map((row) => (
          <li key={row.id}><div><strong>{row.staff_name}</strong> {row.starts_on === row.ends_on ? row.starts_on : `${row.starts_on} to ${row.ends_on}`} {row.status !== "approved" && <Status value={row.status} />}<small>{KINDS[row.kind]}{manage && row.note && ` · ${row.note}`}</small></div>
            {manage && <button className="link" aria-label={`Remove leave of ${row.staff_name} from ${row.starts_on}`} disabled={busy} onClick={() => run(async () => { await api(`/leave/${row.id}`, "DELETE"); await leave.reload(); })}>Remove</button>}</li>))}</ul>}
      </section>
      {adding && staff.data && <LeaveForm staff={staff.data.filter((person) => person.active)} today={today} onClose={() => setAdding(false)} onSaved={(affected) => { setAdding(false); void leave.reload(); setMessage({ ok: affected === 0, text: affected ? `Leave saved. ${affected} booked appointments fall in this period. Move or cancel them in the calendar.` : "Leave saved." }); }} />}
      {editing && <Correct row={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void records.reload(); }} />}
    </>
  );
}

function LeaveForm({ staff, today, onClose, onSaved }: { staff: Staff[]; today: string; onClose: () => void; onSaved: (affected: number) => void }) {
  const [form, setForm] = useState({ staff_id: staff[0].id, starts_on: today, ends_on: today, kind: "annual", note: "" });
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title="Add leave" onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={() => {}} onSave={async () => onSaved((await api<{ affected: number }>("/leave", "POST", form)).affected)}>
        <div className="columns"><label>Staff member<select value={form.staff_id} onChange={(e) => set({ staff_id: e.target.value })}>{staff.map((person) => <option key={person.id} value={person.id}>{person.full_name}</option>)}</select></label>
          <label>Kind<select value={form.kind} onChange={(e) => set({ kind: e.target.value })}>{Object.entries(KINDS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <label>First day<input required type="date" value={form.starts_on} onChange={(e) => set({ starts_on: e.target.value, ends_on: e.target.value > form.ends_on ? e.target.value : form.ends_on })} /></label>
          <label>Last day<input required type="date" min={form.starts_on} value={form.ends_on} onChange={(e) => set({ ends_on: e.target.value })} /></label></div>
        <label>Note<input maxLength={300} value={form.note} onChange={(e) => set({ note: e.target.value })} /></label>
      </SaveForm>
    </Dialog>
  );
}

function Correct({ row, onClose, onSaved }: { row: Attendance; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({ local_in: row.local_in, local_out: row.local_out ?? "", note: row.note ?? "" });
  const [removing, setRemoving] = useState(false);
  const [problem, setProblem] = useState("");
  return (
    <Dialog title={`Correct ${row.staff_name}`} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => api(`/attendance/${row.id}`, "PUT", { ...form, local_out: form.local_out || null })}>
        <div className="columns"><label>In<input required type="datetime-local" value={form.local_in} onChange={(e) => setForm({ ...form, local_in: e.target.value })} /></label>
          <label>Out<input type="datetime-local" min={form.local_in} value={form.local_out} onChange={(e) => setForm({ ...form, local_out: e.target.value })} /></label></div>
        <label>Note<input maxLength={300} placeholder="Forgot to clock out" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
      </SaveForm>
      <Notice>{problem}</Notice>
      {removing ? <div className="confirm"><p>Remove this record?</p><div className="form-actions"><button className="secondary" onClick={() => setRemoving(false)}>Keep it</button><button className="danger" onClick={() => api(`/attendance/${row.id}`, "DELETE").then(onSaved, (failure) => setProblem(errorText(failure)))}>Yes, remove it</button></div></div> : <button className="link" onClick={() => setRemoving(true)}>Remove this record</button>}
    </Dialog>
  );
}
