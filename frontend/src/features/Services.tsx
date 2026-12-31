import { useState } from "react";
import { api } from "../api";
import { Branch, Service, Session, TaxRate } from "../types";
import { can, Dialog, Empty, money, moneyStep, Notice, PageHead, SaveForm, Status, TaxSelect, useLoad } from "../ui";

export function Services({ session, branches }: { session: Session; branches: Branch[] }) {
  const { data, error, reload } = useLoad(() => api<Service[]>("/services"), []);
  const taxes = useLoad(() => api<TaxRate[]>("/tax-rates"), []);
  const [editing, setEditing] = useState<Service | "new" | null>(null);
  const manage = can(session, "catalog.manage");
  return (
    <>
      <PageHead title="Services" note="What you offer, how long it takes and what it costs.">
        {manage && <button disabled={!taxes.data} onClick={() => setEditing("new")}>Add service</button>}
      </PageHead>
      <Notice>{error || taxes.error}</Notice>
      <section className="panel">
        {!data ? !error && <p className="muted" role="status">Loading…</p> : data.length === 0 ? <Empty title="No services yet">Add one, for example Haircut, 45 minutes.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Service</th><th>Category</th><th>Duration</th><th className="number">Price</th><th /></tr></thead>
            <tbody>{data.map((item) => (
              <tr key={item.id}>
                <td>{item.name} {!item.active && <Status value="inactive" />}</td><td>{item.category ?? "–"}</td>
                <td>{item.duration_minutes} min{item.buffer_minutes > 0 && ` + ${item.buffer_minutes} min after`}</td>
                <td className="number">{money(item.price, session.currency_code)}{item.branch_terms.length > 0 && <small>Differs by branch</small>}</td>
                <td className="number">{manage && <button className="link" disabled={!taxes.data} aria-label={`Edit ${item.name}`} onClick={() => setEditing(item)}>Edit</button>}</td>
              </tr>))}
            </tbody>
          </table></div>
        )}
      </section>
      {editing && taxes.data && <ServiceForm session={session} branches={branches.filter((branch) => branch.active)} rates={taxes.data} service={editing === "new" ? null : editing} categories={[...new Set((data ?? []).flatMap((item) => item.category ?? []))]}
        onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void reload(); }} />}
    </>
  );
}

function ServiceForm({ session, branches, rates, service, categories, onClose, onSaved }: { session: Session; branches: Branch[]; rates: TaxRate[]; service: Service | null; categories: string[]; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({
    name: service?.name ?? "", category: service?.category ?? "", description: service?.description ?? "",
    duration_minutes: String(service?.duration_minutes ?? 30), buffer_minutes: String(service?.buffer_minutes ?? 0),
    price: service ? Number(service.price).toFixed(session.currency_decimals) : "", tax_rate_id: service?.tax_rate_id ?? "", active: service?.active ?? true,
  });
  const [terms, setTerms] = useState(() => branches.map((branch) => { const own = service?.branch_terms.find((item) => item.branch_id === branch.id); return { branch_id: branch.id, name: branch.name, offered: own?.offered ?? true, price: own?.price ? Number(own.price).toFixed(session.currency_decimals) : "" }; }));
  const setBranch = (id: string, change: Partial<(typeof terms)[number]>) => setTerms(terms.map((item) => (item.branch_id === id ? { ...item, ...change } : item)));
  const hidden = (service?.branch_terms ?? []).filter((item) => !branches.some((branch) => branch.id === item.branch_id)); // closed branches keep theirs
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title={service ? "Edit service" : "Add service"} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => api(service ? `/services/${service.id}` : "/services", service ? "PUT" : "POST", {
        ...form, tax_rate_id: form.tax_rate_id || null, duration_minutes: Number(form.duration_minutes), buffer_minutes: Number(form.buffer_minutes),
        branches: [...hidden, ...terms.map((item) => ({ branch_id: item.branch_id, offered: item.offered, price: item.price || null }))],
      })}>
        <label>Name<input required minLength={2} value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <label>Category<input list="categories" placeholder="Hair, Nails, Spa…" value={form.category} onChange={(e) => set({ category: e.target.value })} /></label>
        <datalist id="categories">{categories.map((item) => <option key={item} value={item} />)}</datalist>
        <div className="columns">
          <label>Duration (minutes)<input required type="number" min={5} max={720} value={form.duration_minutes} onChange={(e) => set({ duration_minutes: e.target.value })} /></label>
          <label>Clean-up time after (minutes)<input required type="number" min={0} max={240} value={form.buffer_minutes} onChange={(e) => set({ buffer_minutes: e.target.value })} /></label>
        </div>
        <div className="columns"><label>Price ({session.currency_code})<input required type="number" min={0} step={moneyStep(session)} value={form.price} onChange={(e) => set({ price: e.target.value })} /></label>
          <TaxSelect value={form.tax_rate_id} rates={rates} onChange={(tax_rate_id) => set({ tax_rate_id })} /></div>
        {branches.length > 1 && <fieldset><legend>Branches</legend>{terms.map((item) => (
          <div className="branch-line" key={item.branch_id}><label className="check"><input type="checkbox" checked={item.offered} onChange={(e) => setBranch(item.branch_id, { offered: e.target.checked })} />{item.name}</label>
            <input type="number" min={0} step={moneyStep(session)} disabled={!item.offered} aria-label={`Price at ${item.name}`} placeholder={item.offered ? `Usual price ${form.price}` : "Not offered"} value={item.price} onChange={(e) => setBranch(item.branch_id, { price: e.target.value })} /></div>))}</fieldset>}
        <label>Description<textarea rows={2} maxLength={1000} value={form.description} onChange={(e) => set({ description: e.target.value })} /></label>
        <label className="check"><input type="checkbox" checked={form.active} onChange={(e) => set({ active: e.target.checked })} />Can be booked</label>
      </SaveForm>
    </Dialog>
  );
}
