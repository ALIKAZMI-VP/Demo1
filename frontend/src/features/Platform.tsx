import { useState } from "react";
import { api, publicApi } from "../api";
import { Regions, SalonRow } from "../types";
import { Dialog, Empty, errorText, Notice, PageHead, SaveForm, Status, useLoad } from "../ui";
import { useDelayed } from "./Customers";

const PAGE_SIZE = 25;

export function Platform() {
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const text = useDelayed(search);
  const { data, error, reload } = useLoad(() => api<{ total: number; active: number; items: SalonRow[] }>(`/platform/salons?${new URLSearchParams({ search: text, limit: String(PAGE_SIZE), offset: String(offset) })}`), [text, offset]);
  const [suspending, setSuspending] = useState<SalonRow | null>(null);
  const [problem, setProblem] = useState("");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<SalonRow | null>(null);
  const change = (id: string, status: string) => api(`/platform/salons/${id}/status`, "POST", { status });
  return (
    <>
      <PageHead title="All salons" note={data && `${data.active} active`}><button onClick={() => setAdding(true)}>Add salon</button></PageHead>
      <Notice>{error || problem}</Notice>
      <section className="panel">
        <input type="search" aria-label="Search salons" placeholder="Search by name or code" value={search} onChange={(e) => { setSearch(e.target.value); setOffset(0); }} />
        {!data ? !error && <p className="muted" role="status">Loading…</p> : data.items.length === 0 ? <Empty title="No salon found" /> : <div className="table-wrap"><table>
          <thead><tr><th>Salon</th><th>Owner</th><th>Country</th><th className="number">Branches</th><th className="number">Recent and upcoming appointments</th><th>Online</th><th /></tr></thead>
          <tbody>{data.items.map((item) => <tr key={item.id}><td>{item.name} {item.status !== "active" && <Status value="suspended" />}<small>{item.slug} · since {item.created_on}</small></td><td>{item.owner_name}<small>{item.owner_email}</small></td><td>{item.country_code}</td><td className="number">{item.branches}</td><td className="number">{item.appointments}</td><td>{item.online ? "Yes" : "No"}</td>
            <td className="number"><button className="link" aria-label={`Manage ${item.name}`} onClick={() => setEditing(item)}>Manage</button> {item.status === "active" ? <button className="link" aria-label={`Suspend ${item.name}`} onClick={() => setSuspending(item)}>Suspend</button> : <button className="link" aria-label={`Reactivate ${item.name}`} onClick={() => change(item.id, "active").then(() => { setProblem(""); return reload(); }, (failure) => setProblem(errorText(failure)))}>Reactivate</button>}</td></tr>)}</tbody></table></div>}
        {data && data.total > PAGE_SIZE && <div className="pager"><button className="secondary" disabled={!offset} onClick={() => setOffset(offset - PAGE_SIZE)}>Previous</button><span>{offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}</span><button className="secondary" disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></div>}
      </section>
      <p className="muted">You see counts only. Each salon's customers, prices and money stay private to that salon.</p>
      {adding && <AddSalon onClose={() => setAdding(false)} onSaved={() => { setAdding(false); void reload(); }} />}
      {editing && <Manage salon={editing} onClose={() => { setEditing(null); void reload(); }} />}
      {suspending && <Dialog title={`Suspend ${suspending.name}?`} onClose={() => setSuspending(null)}><SaveForm label="Suspend salon" onCancel={() => setSuspending(null)} onDone={() => { setSuspending(null); void reload(); }} onSave={() => change(suspending.id, "suspended")}><p>Nobody from this salon can sign in, and it disappears from the public pages. Its data is kept, and you can reactivate it.</p></SaveForm></Dialog>}
    </>
  );
}

function AddSalon({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const regions = useLoad(() => publicApi<Regions>("/regions"), []);
  const [form, setForm] = useState({ name: "", slug: "", country_code: "PK", owner_name: "", owner_email: "", owner_password: "" });
  const [ownSlug, setOwnSlug] = useState(false);
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const country = regions.data?.countries.find((item) => item.code === form.country_code);
  const codeOf = (name: string) => name.toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  return (
    <Dialog title="Add salon" onClose={onClose}><Notice>{regions.error}</Notice>
      <SaveForm label="Create salon" disabled={!country} onCancel={onClose} onDone={onSaved} onSave={() => api("/platform/salons", "POST", { ...form, currency_code: country!.currency, timezone_id: country!.timezone })}>
        <label>Salon name<input required minLength={2} maxLength={200} value={form.name} onChange={(e) => set({ name: e.target.value, ...(ownSlug ? {} : { slug: codeOf(e.target.value) }) })} /></label>
        <div className="columns"><label>Salon code<input required minLength={2} maxLength={100} pattern="[a-z0-9\-]+" value={form.slug} onChange={(e) => { setOwnSlug(true); set({ slug: e.target.value.toLowerCase() }); }} /></label>
          <label>Country<select value={form.country_code} onChange={(e) => set({ country_code: e.target.value })}>{regions.data?.countries.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label>
          <label>Owner's name<input required minLength={2} value={form.owner_name} onChange={(e) => set({ owner_name: e.target.value })} /></label>
          <label>Owner's email<input required type="email" autoComplete="off" value={form.owner_email} onChange={(e) => set({ owner_email: e.target.value })} /></label></div>
        <label>First password<input required type="password" minLength={12} maxLength={128} autoComplete="new-password" value={form.owner_password} onChange={(e) => set({ owner_password: e.target.value })} /><small>At least 12 characters. Ask the owner to change it under Settings.</small></label>
        {country && <p className="muted">Currency {country.currency}, time zone {country.timezone}.</p>}
      </SaveForm></Dialog>
  );
}

function Manage({ salon, onClose }: { salon: SalonRow; onClose: () => void }) {
  const [name, setName] = useState(salon.name);
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const run = (work: () => Promise<unknown>, done: string) => work().then(() => { setMessage({ text: done, ok: true }); setPassword(""); }, (failure) => setMessage({ text: errorText(failure), ok: false }));
  return (
    <Dialog title={`Manage ${salon.name}`} onClose={onClose}>
      <dl className="facts wide"><div><dt>Salon code</dt><dd>{salon.slug}</dd></div><div><dt>Owner</dt><dd>{salon.owner_name}, {salon.owner_email}</dd></div><div><dt>Since</dt><dd>{salon.created_on}</dd></div></dl>
      {message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
      <form onSubmit={(e) => { e.preventDefault(); void run(() => api(`/platform/salons/${salon.id}`, "PUT", { name }), "The name is saved."); }}>
        <label>Salon name<input required minLength={2} maxLength={200} value={name} onChange={(e) => setName(e.target.value)} /></label><div><button disabled={name === salon.name}>Save name</button></div></form>
      <form className="spaced" onSubmit={(e) => { e.preventDefault(); void run(() => api(`/platform/salons/${salon.id}/owner-password`, "POST", { password }), "The new password is set, and the owner is signed out everywhere."); }}>
        <label>New password for the owner<input required type="password" minLength={12} maxLength={128} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /><small>Only for an owner who is locked out and asked you. It is recorded in the salon's activity log.</small></label><div><button className="secondary">Set password</button></div></form>
    </Dialog>
  );
}
