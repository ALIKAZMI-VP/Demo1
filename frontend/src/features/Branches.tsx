import { useState } from "react";
import { api, publicApi } from "../api";
import { Branch, Place, Session, SpecialDay } from "../types";
import { can, DAYS, Dialog, errorText, HoursEditor, Notice, PageHead, SaveForm, Status, useLoad } from "../ui";

type Options = { countries: { code: string; name: string }[]; timezones: string[] };

export function Branches({ session, branches, reloadBranches }: { session: Session; branches: Branch[]; reloadBranches: () => Promise<void> }) {
  const options = useLoad(() => api<Options>("/branches/options"), []);
  const [editing, setEditing] = useState<Branch | "new" | null>(null);
  const [closing, setClosing] = useState<Branch | null>(null);
  const manage = can(session, "catalog.manage");
  return (
    <>
      <PageHead title="Branches" note="Locations, contact details and opening hours.">
        {manage && <button disabled={!options.data} onClick={() => setEditing("new")}>Add branch</button>}
      </PageHead>
      <Notice>{options.error}</Notice>
      <div className="cards">{branches.map((branch) => (
        <section className="panel" key={branch.id}>
          <h2>{branch.name} {!branch.active && <Status value="inactive" />}</h2>
          <p className="muted">{[branch.address, branch.city, branch.postal_code].filter(Boolean).join(", ") || "No address yet"}<br />{branch.phone ?? "No phone yet"}<br />{branch.whatsapp && <>WhatsApp {branch.whatsapp}<br /></>}{branch.timezone_id}</p>
          <dl className="hours">{DAYS.map((name, weekday) => {
            const day = branch.hours.find((item) => item.weekday === weekday);
            return <div key={name}><dt>{name}</dt><dd>{day ? `${day.opens} – ${day.closes}` : "Closed"}</dd></div>;
          })}</dl>
          {manage && <button className="secondary" disabled={!options.data} aria-label={`Edit ${branch.name}`} onClick={() => setEditing(branch)}>Edit</button>} <button className="link" aria-label={`Holidays of ${branch.name}`} onClick={() => setClosing(branch)}>Holidays and special hours</button>
        </section>))}
      </div>
      {closing && <SpecialDays branch={closing} manage={manage} onClose={() => setClosing(null)} />}
      {editing && options.data && <BranchForm session={session} options={options.data} branch={editing === "new" ? null : editing}
        onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void reloadBranches(); }} />}
    </>
  );
}

function BranchForm({ session, options, branch, onClose, onSaved }: { session: Session; options: Options; branch: Branch | null; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({
    name: branch?.name ?? "", phone: branch?.phone ?? "", whatsapp: branch?.whatsapp ?? "", address: branch?.address ?? "", city: branch?.city ?? "",
    postal_code: branch?.postal_code ?? "", country_code: branch?.country_code ?? session.country_code,
    timezone_id: branch?.timezone_id ?? session.timezone_id, latitude: branch?.latitude ?? null, longitude: branch?.longitude ?? null, active: branch?.active ?? true,
    hours: branch?.hours ?? DAYS.map((_, weekday) => ({ weekday, opens: "09:00", closes: "21:00" })),
  });
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title={branch ? "Edit branch" : "Add branch"} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => api(branch ? `/branches/${branch.id}` : "/branches", branch ? "PUT" : "POST", form)}>
        <div className="columns">
          <label>Name<input required minLength={2} value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>
          <label>Phone<input type="tel" value={form.phone} onChange={(e) => set({ phone: e.target.value })} /></label>
        </div>
        <label>WhatsApp number for customers<input type="tel" placeholder="0300 1234567" value={form.whatsapp} onChange={(e) => set({ whatsapp: e.target.value })} /><small>Customers see a WhatsApp button on your booking pages. Leave empty to hide it.</small></label>
        <label>Address<input value={form.address} onChange={(e) => set({ address: e.target.value })} /></label>
        <div className="columns">
          <label>City<input value={form.city} onChange={(e) => set({ city: e.target.value })} /></label>
          <label>Postal code<input value={form.postal_code} onChange={(e) => set({ postal_code: e.target.value })} /></label>
          <label>Country<select value={form.country_code} onChange={(e) => set({ country_code: e.target.value })}>{options.countries.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label>
          <label>Time zone<select value={form.timezone_id} onChange={(e) => set({ timezone_id: e.target.value })}>{options.timezones.map((item) => <option key={item}>{item}</option>)}</select></label>
        </div>
        <Position address={[form.address, form.city, options.countries.find((item) => item.code === form.country_code)?.name].filter(Boolean).join(", ")} value={form} onChange={set} />
        <HoursEditor legend="Opening hours" value={form.hours} onChange={(hours) => set({ hours })} />
        <label className="check"><input type="checkbox" checked={form.active} onChange={(e) => set({ active: e.target.checked })} />Open for business</label>
      </SaveForm>
    </Dialog>
  );
}

type Spot = { latitude: number | null; longitude: number | null };

/** Where the branch is on the map, so customers can search by distance. */
function Position({ address, value, onChange }: { address: string; value: Spot; onChange: (spot: Spot) => void }) {
  const [places, setPlaces] = useState<Place[]>([]);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  async function find() {
    setBusy(true);
    setProblem("");
    try { const found = await publicApi<Place[]>(`/geocode?${new URLSearchParams({ q: address })}`); setPlaces(found); if (!found.length) setProblem("This address was not found. Shorten it to the street or area, or type the position."); } catch (failure) { setProblem(errorText(failure)); }
    setBusy(false);
  }
  const here = () => navigator.geolocation?.getCurrentPosition(({ coords }) => { onChange({ latitude: Number(coords.latitude.toFixed(6)), longitude: Number(coords.longitude.toFixed(6)) }); setProblem(""); }, () => setProblem("Your browser did not give your location."), { enableHighAccuracy: true, timeout: 10000 });
  const number = (text: string) => (text === "" ? null : Number(text));
  return (
    <fieldset><legend>Position on the map</legend>
      <div className="row"><button type="button" className="secondary" disabled={busy || address.length < 3} onClick={find}>Find from the address</button><button type="button" className="secondary" onClick={here}>I am at the branch now</button></div>
      {places.length > 0 && <div className="choices spaced">{places.map((place, index) => <button type="button" className="secondary left" key={index} onClick={() => { onChange({ latitude: Number(place.latitude.toFixed(6)), longitude: Number(place.longitude.toFixed(6)) }); setPlaces([]); }}>{place.label}</button>)}</div>}
      <Notice>{problem}</Notice>
      <div className="columns spaced"><label>Latitude<input type="number" min={-90} max={90} step="any" value={value.latitude ?? ""} onChange={(e) => onChange({ latitude: number(e.target.value), longitude: value.longitude })} /></label>
        <label>Longitude<input type="number" min={-180} max={180} step="any" value={value.longitude ?? ""} onChange={(e) => onChange({ latitude: value.latitude, longitude: number(e.target.value) })} /></label></div>
      <p className="muted hint">Without a position, the branch does not appear in distance searches or on the map.</p>
    </fieldset>
  );
}

function SpecialDays({ branch, manage, onClose }: { branch: Branch; manage: boolean; onClose: () => void }) {
  const { data, error, reload } = useLoad(() => api<SpecialDay[]>(`/branches/${branch.id}/special-days`), [branch.id]);
  const empty = { day: "", open: false, opens: "10:00", closes: "18:00", note: "" };
  const [form, setForm] = useState(empty);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  async function run(work: () => Promise<string>) {
    try { const text = await work(); setMessage(text ? { text, ok: !text.includes("Move") } : null); await reload(); } catch (failure) { setMessage({ text: errorText(failure), ok: false }); }
  }
  return (
    <Dialog title={`Holidays of ${branch.name}`} onClose={onClose}>
      <Notice>{error}</Notice>{message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
      {data && (data.length === 0 ? <p className="muted">No special days planned. The weekly hours apply.</p> : <ul className="history lines">{data.map((item) => (
        <li key={item.id}><div><strong>{item.day}</strong> {item.opens ? `${item.opens} – ${item.closes}` : "Closed"}<small>{item.note}</small></div>{manage && <button className="link" aria-label={`Remove ${item.day}`} onClick={() => run(async () => { await api(`/special-days/${item.id}`, "DELETE"); return ""; })}>Remove</button>}</li>))}</ul>)}
      {manage && <form className="spaced" onSubmit={(event) => { event.preventDefault(); void run(async () => {
        const { affected } = await api<{ affected: number }>(`/branches/${branch.id}/special-days`, "POST", { day: form.day, note: form.note, opens: form.open ? form.opens : null, closes: form.open ? form.closes : null });
        setForm(empty);
        return affected ? `Saved. ${affected} booked appointments no longer fit. Move or cancel them in the calendar.` : "Saved.";
      }); }}>
        <h2>Add a day</h2>
        <div className="columns"><label>Day<input required type="date" value={form.day} onChange={(e) => set({ day: e.target.value })} /></label><label>Reason<input maxLength={200} placeholder="Eid" value={form.note} onChange={(e) => set({ note: e.target.value })} /></label></div>
        <label className="check"><input type="checkbox" checked={form.open} onChange={(e) => set({ open: e.target.checked })} />Open, with different hours</label>
        {form.open && <div className="columns"><label>Opens<input required type="time" value={form.opens} onChange={(e) => set({ opens: e.target.value })} /></label><label>Closes<input required type="time" value={form.closes} onChange={(e) => set({ closes: e.target.value })} /></label></div>}
        <div className="form-actions"><button>Add day</button></div></form>}
    </Dialog>
  );
}
