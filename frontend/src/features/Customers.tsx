import { useEffect, useState } from "react";
import { api } from "../api";
import { Appointment, Benefits, Customer, InvoiceSummary, Session } from "../types";
import { can, clock, Dialog, Empty, errorText, longDate, money, Notice, PageHead, planTerms, SaveForm, Stars, Status, useLoad, WhatsAppLink } from "../ui";

const PAGE_SIZE = 25;
export type CustomerPage = { total: number; items: Customer[] };

/** Wait until typing pauses before searching. */
export function useDelayed(value: string) {
  const [delayed, setDelayed] = useState(value);
  useEffect(() => { const timer = setTimeout(() => setDelayed(value), 250); return () => clearTimeout(timer); }, [value]);
  return delayed;
}

export function Customers({ session }: { session: Session }) {
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const text = useDelayed(search);
  const { data, error, reload } = useLoad(() => api<CustomerPage>(`/customers?${new URLSearchParams({ search: text, limit: String(PAGE_SIZE), offset: String(offset) })}`), [text, offset]);
  const [editing, setEditing] = useState<Customer | "new" | null>(null);
  const [viewing, setViewing] = useState<Customer | null>(null);
  return (
    <>
      <PageHead title="Customers" note={data && `${data.total} ${text ? "found" : "in total"}`}>
        <button onClick={() => setEditing("new")}>Add customer</button>
      </PageHead>
      <Notice>{error}</Notice>
      <section className="panel">
        <input type="search" aria-label="Search customers" placeholder="Search by name, phone or email" value={search} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} />
        {!data ? !error && <p className="muted" role="status">Loading…</p> : data.items.length === 0 ? <Empty title={text ? "No customer matches your search" : "No customers yet"} /> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Name</th><th>Phone</th><th>Email</th><th /></tr></thead>
            <tbody>{data.items.map((item) => (
              <tr key={item.id}>
                <td>{item.full_name} {!item.active && <Status value="inactive" />}{item.rating !== null && <small><Stars value={item.rating} /></small>}{item.points > 0 && <small>{item.points} points</small>}<small className="clip">{item.notes}</small></td><td>{item.phone ? <>{item.phone}<small><WhatsAppLink phone={item.phone} text={`Hello ${item.full_name}, this is ${session.salon_name}.`} /></small></> : "–"}</td><td>{item.email ?? "–"}</td>
                <td className="number"><button className="link" aria-label={`History of ${item.full_name}`} onClick={() => setViewing(item)}>History</button> <button className="link" aria-label={`Edit ${item.full_name}`} onClick={() => setEditing(item)}>Edit</button></td>
              </tr>))}
            </tbody>
          </table></div>
        )}
        {data && data.total > PAGE_SIZE && (
          <div className="pager">
            <button className="secondary" disabled={offset === 0} onClick={() => setOffset(offset - PAGE_SIZE)}>Previous</button>
            <span>{offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}</span>
            <button className="secondary" disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button>
          </div>
        )}
      </section>
      {editing && <CustomerForm customer={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void reload(); }} />}
      {viewing && <History session={session} customer={viewing} onClose={() => setViewing(null)} />}
    </>
  );
}

function History({ session, customer, onClose }: { session: Session; customer: Customer; onClose: () => void }) {
  const { data, error } = useLoad(() => api<Appointment[]>(`/customers/${customer.id}/appointments`), [customer.id]);
  const sales = useLoad(async () => (can(session, "billing.manage") ? (await api<{ items: InvoiceSummary[] }>(`/invoices?customer_id=${customer.id}&limit=50`)).items : []), [customer.id]);
  return (
    <Dialog title={customer.full_name} onClose={onClose}>
      <Notice>{error}</Notice>
      {customer.notes && <p className="note">{customer.notes}</p>}
      {!data ? !error && <p className="muted" role="status">Loading…</p> : data.length === 0 ? <Empty title="No appointments yet" /> : (
        <ul className="history">{data.map((item) => (
          <li key={item.id}><strong>{longDate(item.local_start.slice(0, 10))}, {clock(item.local_start)}</strong> <Status value={item.status} />
            <small>{item.services.map((line) => line.name).join(", ")} with {item.staff_name} · {money(item.total_price, item.currency_code)}</small></li>))}
        </ul>
      )}
      <BenefitList session={session} customer={customer} />
      <Notice>{sales.error}</Notice>
      {sales.data && sales.data.length > 0 && <><h2 className="spaced">Invoices</h2><ul className="history">{sales.data.map((item) => (
        <li key={item.id}>#{item.number} · {item.local_time.slice(0, 10)} · {money(item.due, item.currency_code)} <Status value={item.status} />{Number(item.balance) > 0 && <small>Still owes {money(item.balance, item.currency_code)}</small>}</li>))}</ul></>}
    </Dialog>
  );
}

function BenefitList({ session, customer }: { session: Session; customer: Customer }) {
  const { data, error, reload } = useLoad(() => api<Benefits>(`/customers/${customer.id}/benefits`), [customer.id]);
  const [cancelling, setCancelling] = useState("");
  const [change, setChange] = useState("");
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const adjust = can(session, "billing.adjust");
  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    try { await work(); setProblem(""); setCancelling(""); setChange(""); setReason(""); await reload(); } catch (failure) { setProblem(errorText(failure)); }
    setBusy(false);
  }
  if (!data) return error ? <Notice>{error}</Notice> : null;
  return (
    <>
      <Notice>{problem}</Notice>
      {data.plans.length > 0 && <><h2 className="spaced">Memberships and packages</h2><ul className="history">{data.plans.map((plan) => (
        <li key={plan.id}><strong>{plan.name}</strong> <Status value={plan.status} /><small>{plan.starts_on} to {plan.ends_on} · {planTerms([], plan.service_discount, plan.product_discount) || "Prepaid services"}</small>
          {plan.services.map((item) => <small key={item.service_id}>{item.name}: {item.left} of {item.total} left</small>)}
          {adjust && ["active", "upcoming"].includes(plan.status) && (cancelling === plan.id
            ? <div className="confirm"><p>Cancel {plan.name}? This cannot be undone. Money is not returned automatically: refund its invoice if needed.</p><div className="form-actions"><button className="secondary" onClick={() => setCancelling("")}>Keep it</button><button className="danger" disabled={busy} onClick={() => run(() => api(`/customer-plans/${plan.id}/cancel`, "POST"))}>Yes, cancel it</button></div></div>
            : <button className="link" aria-label={`Cancel ${plan.name}`} onClick={() => setCancelling(plan.id)}>Cancel plan</button>)}</li>))}</ul></>}
      {(data.points > 0 || data.history.length > 0 || Number(data.point_value) > 0) && <><h2 className="spaced">Points: {data.points}</h2>
        <ul className="history">{data.history.slice(0, 8).map((item, index) => <li key={index}><strong>{item.change > 0 ? "+" : ""}{item.change}</strong> {item.reason}<small>{item.local_time.replace("T", " ")} · balance {item.balance}</small></li>)}</ul>
        {adjust && <form className="points-form" onSubmit={(event) => { event.preventDefault(); void run(() => api(`/customers/${customer.id}/points`, "POST", { change: Number(change), reason })); }}>
          <label>Add or remove points<input required type="number" step={1} placeholder="50 or -50" value={change} onChange={(e) => setChange(e.target.value)} /></label>
          <label>Reason<input required minLength={3} maxLength={150} value={reason} onChange={(e) => setReason(e.target.value)} /></label><button className="secondary" disabled={busy}>Save</button></form>}</>}
    </>
  );
}

export function CustomerForm({ customer, name = "", phone = "", onClose, onSaved }: { customer: Customer | null; name?: string; phone?: string; onClose: () => void; onSaved: (saved: Customer) => void }) {
  const [form, setForm] = useState({
    full_name: customer?.full_name ?? name, phone: customer?.phone ?? phone, email: customer?.email ?? "", notes: customer?.notes ?? "",
    marketing_consent: customer?.marketing_consent ?? false, email_updates: customer?.email_updates ?? true, whatsapp_updates: customer?.whatsapp_updates ?? false, active: customer?.active ?? true,
  });
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title={customer ? "Edit customer" : "Add customer"} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={() => {}} onSave={async () => onSaved(await api<Customer>(customer ? `/customers/${customer.id}` : "/customers", customer ? "PUT" : "POST", form))}>
        <label>Full name<input required minLength={2} value={form.full_name} onChange={(e) => set({ full_name: e.target.value })} /></label>
        <div className="columns">
          <label>Phone<input type="tel" placeholder="0300 1234567" value={form.phone} onChange={(e) => set({ phone: e.target.value })} /></label>
          <label>Email<input type="email" value={form.email} onChange={(e) => set({ email: e.target.value })} /></label>
        </div>
        <label>Notes<textarea rows={3} maxLength={2000} placeholder="Preferences or allergies" value={form.notes} onChange={(e) => set({ notes: e.target.value })} /></label>
        <label className="check"><input type="checkbox" checked={form.email_updates} onChange={(e) => set({ email_updates: e.target.checked })} />Send appointment emails and reminders</label>
        <label className="check"><input type="checkbox" checked={form.whatsapp_updates} onChange={(e) => set({ whatsapp_updates: e.target.checked })} />Agreed to appointment messages on WhatsApp</label>
        <label className="check"><input type="checkbox" checked={form.marketing_consent} onChange={(e) => set({ marketing_consent: e.target.checked })} />Agreed to receive marketing messages</label>
        {customer && <label className="check"><input type="checkbox" checked={form.active} onChange={(e) => set({ active: e.target.checked })} />Active customer</label>}
      </SaveForm>
    </Dialog>
  );
}
