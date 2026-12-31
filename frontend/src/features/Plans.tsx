import { useState } from "react";
import { api } from "../api";
import { CustomerPlan, Plan, Service, Session, TaxRate } from "../types";
import { can, Dialog, Empty, money, moneyStep, Notice, PageHead, planTerms, SaveForm, Status, TaxSelect, useLoad } from "../ui";

const PAGE_SIZE = 25;
const VIEWS = { active: "Current", ending: "Ending within 30 days", ended: "Ended recently" };

export function Plans({ session }: { session: Session }) {
  const { data, error, reload } = useLoad(async () => {
    const [plans, services, rates] = await Promise.all([api<Plan[]>("/plans"), api<Service[]>("/services"), api<TaxRate[]>("/tax-rates")]);
    return { plans, services, rates };
  }, []);
  const [editing, setEditing] = useState<Plan | "new" | null>(null);
  const manage = can(session, "catalog.manage");
  const nameOf = (id: string) => data?.services.find((service) => service.id === id)?.name ?? "";
  return (
    <>
      <PageHead title="Memberships and packages" note="Sell discounts or services in advance. Sell them under Sales, New sale.">
        {manage && <button disabled={!data} onClick={() => setEditing("new")}>Add plan</button>}
      </PageHead>
      <Notice>{error}</Notice>
      <section className="panel"><h2>Plans you sell</h2>
        {!data ? !error && <p className="muted" role="status">Loading…</p> : data.plans.length === 0 ? <Empty title="No plans yet">For example 5 haircuts for the price of 4, or 10% off everything for a year.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Plan</th><th>Gives</th><th>Valid for</th><th className="number">Price</th><th /></tr></thead>
            <tbody>{data.plans.map((plan) => (
              <tr key={plan.id}><td>{plan.name} {!plan.active && <Status value="inactive" />}<small>{plan.description}</small></td>
                <td>{planTerms(plan.services.map((item) => ({ name: nameOf(item.service_id), quantity: item.quantity })), plan.service_discount, plan.product_discount)}</td>
                <td>{plan.valid_months} {plan.valid_months === 1 ? "month" : "months"}</td><td className="number">{money(plan.price, session.currency_code)}</td>
                <td className="number">{manage && <button className="link" aria-label={`Edit ${plan.name}`} onClick={() => setEditing(plan)}>Edit</button>}</td></tr>))}
            </tbody></table></div>
        )}
      </section>
      {can(session, "customers.manage") && <Holders />}
      {editing && data && <PlanForm session={session} plan={editing === "new" ? null : editing} services={data.services} rates={data.rates}
        onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void reload(); }} />}
    </>
  );
}

function Holders() {
  const [show, setShow] = useState<keyof typeof VIEWS>("active");
  const [offset, setOffset] = useState(0);
  const { data, error } = useLoad(() => api<{ total: number; items: CustomerPlan[] }>(`/customer-plans?show=${show}&limit=${PAGE_SIZE}&offset=${offset}`), [show, offset]);
  return (
    <section className="panel">
      <div className="panel-head"><h2>Customers with a plan</h2><select className="auto" aria-label="Show" value={show} onChange={(event) => { setShow(event.target.value as keyof typeof VIEWS); setOffset(0); }}>{Object.entries(VIEWS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></div>
      <Notice>{error}</Notice>
      {!data ? !error && <p className="muted" role="status">Loading…</p> : data.items.length === 0 ? <Empty title="Nobody here" /> : (
        <div className="table-wrap"><table>
          <thead><tr><th>Customer</th><th>Plan</th><th>Left</th><th>Last day</th></tr></thead>
          <tbody>{data.items.map((item) => (
            <tr key={item.id}><td>{item.customer_name}<small>{item.customer_phone}</small></td><td>{item.name} {item.status === "upcoming" && <Status value="upcoming" />}</td>
              <td>{item.services.map((row) => `${row.left} of ${row.total} ${row.name}`).join(", ") || planTerms([], item.service_discount, item.product_discount)}</td><td>{item.ends_on}</td></tr>))}
          </tbody></table></div>
      )}
      {data && data.total > PAGE_SIZE && <div className="pager"><button className="secondary" disabled={!offset} onClick={() => setOffset(offset - PAGE_SIZE)}>Previous</button><span>{offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}</span><button className="secondary" disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></div>}
    </section>
  );
}

function PlanForm({ session, plan, services, rates, onClose, onSaved }: { session: Session; plan: Plan | null; services: Service[]; rates: TaxRate[]; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({
    name: plan?.name ?? "", description: plan?.description ?? "", price: plan ? Number(plan.price).toFixed(session.currency_decimals) : "", tax_rate_id: plan?.tax_rate_id ?? "",
    valid_months: String(plan?.valid_months ?? 12), service_discount: String(Number(plan?.service_discount ?? 0)), product_discount: String(Number(plan?.product_discount ?? 0)), active: plan?.active ?? true,
  });
  const [included, setIncluded] = useState((plan?.services ?? []).map((item) => ({ id: item.service_id, quantity: String(item.quantity) })));
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const service = (id: string) => services.find((item) => item.id === id);
  const scale = 10 ** session.currency_decimals;
  const worth = included.reduce((sum, item) => sum + Math.round(Number(service(item.id)?.price ?? 0) * scale) * (Number(item.quantity) || 0), 0) / scale;
  return (
    <Dialog title={plan ? "Edit plan" : "Add plan"} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => api(plan ? `/plans/${plan.id}` : "/plans", plan ? "PUT" : "POST", {
        ...form, tax_rate_id: form.tax_rate_id || null, valid_months: Number(form.valid_months), services: included.map((item) => ({ service_id: item.id, quantity: Number(item.quantity) })),
      })}>
        <label>Name<input required minLength={2} maxLength={180} placeholder="5 haircuts" value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <fieldset><legend>Prepaid services</legend>
          {included.map((item) => (
            <div className="plan-line" key={item.id}><span>{service(item.id)?.name}</span><input required type="number" min={1} max={1000} aria-label={`How many ${service(item.id)?.name}`} value={item.quantity} onChange={(e) => setIncluded(included.map((row) => (row.id === item.id ? { ...row, quantity: e.target.value } : row)))} />
              <button type="button" className="icon" aria-label={`Remove ${service(item.id)?.name}`} onClick={() => setIncluded(included.filter((row) => row.id !== item.id))}>×</button></div>))}
          <select aria-label="Add a prepaid service" value="" onChange={(e) => e.target.value && setIncluded([...included, { id: e.target.value, quantity: "5" }])}><option value="">+ Add a service…</option>
            {services.filter((item) => item.active && !included.some((row) => row.id === item.id)).map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select>
          {worth > 0 && <p className="muted hint">Bought one by one, these cost {money(worth, session.currency_code)}.</p>}
        </fieldset>
        <div className="columns">
          <label>Discount on services (%)<input required type="number" min={0} max={100} step={0.5} value={form.service_discount} onChange={(e) => set({ service_discount: e.target.value })} /></label>
          <label>Discount on products (%)<input required type="number" min={0} max={100} step={0.5} value={form.product_discount} onChange={(e) => set({ product_discount: e.target.value })} /></label>
          <label>Price ({session.currency_code})<input required type="number" min={0} step={moneyStep(session)} value={form.price} onChange={(e) => set({ price: e.target.value })} /></label>
          <TaxSelect value={form.tax_rate_id} rates={rates} onChange={(tax_rate_id) => set({ tax_rate_id })} />
          <label>Valid for (months)<input required type="number" min={1} max={60} value={form.valid_months} onChange={(e) => set({ valid_months: e.target.value })} /></label>
        </div>
        <label>Description<textarea rows={2} maxLength={1000} value={form.description} onChange={(e) => set({ description: e.target.value })} /></label>
        <label className="check"><input type="checkbox" checked={form.active} onChange={(e) => set({ active: e.target.checked })} />Can be sold</label>
        {plan && <p className="muted">Customers who already bought this keep what they bought.</p>}
      </SaveForm>
    </Dialog>
  );
}
