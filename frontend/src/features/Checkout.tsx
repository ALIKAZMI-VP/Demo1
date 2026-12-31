import { useState } from "react";
import { api, newKey } from "../api";
import { Appointment, Benefits, Branch, Customer, Invoice, Plan, Product, Quote, Service, Session, Staff } from "../types";
import { can, Dialog, METHODS, money, moneyStep, Notice, offeredAt, priceAt, SaveForm, useLoad } from "../ui";
import { CustomerPicker } from "./Appointments";
import { useDelayed } from "./Customers";
import { Discounts } from "./Invoice";

type Line = { prepaid?: boolean; key: string; kind: "service" | "product" | "plan"; id: string; name: string; price: string; quantity: string; staffId: string; booked: boolean };

/** Make a sale. With an appointment, its services are already on the bill at the booked price. */
export function Checkout({ session, branch, appointment, onClose, onSaved }: { session: Session; branch: Branch; appointment?: Appointment; onClose: () => void; onSaved: (invoiceId: string) => void }) {
  const { data, error } = useLoad(async () => {
    const [services, products, staff, plans] = await Promise.all([api<Service[]>("/services"), api<Product[]>("/products"), api<Staff[]>("/staff"), api<Plan[]>("/plans")]);
    return { plans: plans.filter((item) => item.active), services: services.filter((item) => offeredAt(item, branch.id)).map((item) => ({ ...item, price: priceAt(item, branch.id) })), products: products.filter((item) => item.active), staff: staff.filter((item) => item.active && item.branch_id === branch.id) };
  }, [branch.id]);
  const [key] = useState(newKey);
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [lines, setLines] = useState<Line[]>(() => (appointment?.services ?? []).map((item) => ({ key: newKey(), kind: "service", id: item.service_id, name: item.name, price: item.price, quantity: "1", staffId: appointment!.staff_id, booked: true })));
  const [discountType, setDiscountType] = useState("amount");
  const [discount, setDiscount] = useState("");
  const [tip, setTip] = useState("");
  const [tipStaffId, setTipStaffId] = useState(appointment?.staff_id ?? "");
  const [payments, setPayments] = useState([{ key: newKey(), method: "cash", amount: "" }]);
  const [note, setNote] = useState("");
  const [points, setPoints] = useState("");
  const customerId = appointment?.customer_id ?? customer?.id ?? null;
  const benefits = useLoad(async () => (customerId ? { customerId, ...(await api<Benefits>(`/customers/${customerId}/benefits`)) } : null), [customerId]);
  const mine = benefits.data?.customerId === customerId ? benefits.data : null;
  const active = (mine?.plans ?? []).filter((plan) => plan.status === "active").reverse(); // the one ending first is used first

  // Match each service to a prepaid plan with enough left. Prepaid is used unless it is switched off.
  const left = new Map<string, number>(active.flatMap((plan) => plan.services.map((item) => [`${plan.id}:${item.service_id}`, item.left] as const)));
  const prepaid = new Map<string, { plan: string; planId: string; left: number }>();
  for (const line of lines) {
    const count = Number(line.quantity) || 1;
    const plan = line.kind === "service" ? active.find((item) => (left.get(`${item.id}:${line.id}`) ?? 0) >= count) : undefined;
    if (!plan) continue;
    const key = `${plan.id}:${line.id}`;
    prepaid.set(line.key, { plan: plan.name, planId: plan.id, left: left.get(key)! });
    if (line.prepaid !== false) left.set(key, left.get(key)! - count);
  }

  const sale = {
    branch_id: branch.id, customer_id: customerId, appointment_id: appointment?.id ?? null, note,
    lines: lines.map((line) => ({ [`${line.kind}_id`]: line.id, quantity: Number(line.quantity) || 1, staff_id: line.staffId || null, ...(line.prepaid !== false && prepaid.has(line.key) ? { customer_plan_id: prepaid.get(line.key)!.planId } : {}) })),
    points: Number(points) || 0,
    discount_type: discountType, discount_value: discount || "0", tip: tip || "0", tip_staff_id: tipStaffId || null,
  };
  // The server works out every total, so the bill always matches what is saved.
  const wanted = lines.length ? JSON.stringify({ ...sale, note: "" }) : "";
  const asked = useDelayed(wanted);
  const quote = useLoad(async () => (asked ? { asked, totals: await api<Quote>("/invoices/quote", "POST", JSON.parse(asked)) } : null), [asked]);
  const totals = quote.data?.asked === wanted && !quote.error ? quote.data.totals : null;
  const scale = 10 ** session.currency_decimals;
  const units = (value: string | number) => Math.round(Number(value) * scale);
  const due = totals ? units(totals.due) : 0;
  // One untouched payment line means "pays everything".
  const paidUnits = payments.map((payment, index) => (payment.amount === "" ? Math.max(due - payments.reduce((sum, other, at) => sum + (at === index ? 0 : units(other.amount || 0)), 0), 0) : units(payment.amount)));
  const blanks = payments.filter((payment) => payment.amount === "").length;
  const unpaid = due - paidUnits.reduce((sum, amount) => sum + amount, 0);
  const show = (amount: number) => money(amount / scale, session.currency_code);
  const change = (lineKey: string, update: Partial<Line>) => setLines(lines.map((line) => (line.key === lineKey ? { ...line, ...update } : line)));

  function add(value: string) {
    const [kind, id] = value.split(":") as [Line["kind"], string];
    const item = kind === "service" ? data!.services.find((row) => row.id === id) : kind === "plan" ? data!.plans.find((row) => row.id === id) : data!.products.find((row) => row.id === id);
    if (item) setLines([...lines, { key: newKey(), kind, id, name: item.name, price: item.price, quantity: "1", staffId: appointment?.staff_id ?? "", booked: false }]);
  }

  return (
    <Dialog title={appointment ? `Payment from ${appointment.customer_name}` : "New sale"} onClose={onClose}>
      <SaveForm label={unpaid > 0 ? "Save with balance" : "Complete sale"} disabled={!totals || unpaid < 0 || blanks > 1 || Boolean(customerId && !mine)} onCancel={onClose} onDone={() => {}} onSave={async () => {
        const saved = await api<Invoice>("/invoices", "POST", {
          ...sale, idempotency_key: key, expected_due: totals!.due,
          payments: payments.map((payment, index) => ({ method: payment.method, amount: (paidUnits[index] / scale).toFixed(session.currency_decimals) })).filter((payment) => Number(payment.amount) > 0),
        });
        onSaved(saved.id);
      }}>
        <Notice>{error || benefits.error}</Notice>
        {!appointment && <><CustomerPicker value={customer} onChange={(value) => { setCustomer(value); setPoints(""); if (!value) setLines(lines.filter((line) => line.kind !== "plan")); }} />{!customer && <p className="muted hint">Optional. Leave empty for a walk-in who pays in full.</p>}</>}
        {mine && (active.length > 0 || mine.points > 0) && <Notice tone="info">{[...active.map((plan) => `${plan.name} until ${plan.ends_on}`), ...(mine.points > 0 ? [`${mine.points} points`] : [])].join(" · ")}</Notice>}
        <fieldset>
          <legend>Items</legend>
          {lines.map((line) => (
            <div className="sale-line" key={line.key}>
              <span>{line.name}<small>{money(line.price, session.currency_code)}{line.booked && " · booked price"}</small>
                {prepaid.has(line.key) && <label className="check prepaid"><input type="checkbox" checked={line.prepaid !== false} onChange={(e) => change(line.key, { prepaid: e.target.checked })} />Prepaid: {prepaid.get(line.key)!.plan} ({prepaid.get(line.key)!.left} left)</label>}</span>
              {line.booked || line.kind === "plan" ? <span className="number">1</span> : <input type="number" required min={1} max={1000} aria-label={`Quantity of ${line.name}`} value={line.quantity} onChange={(e) => change(line.key, { quantity: e.target.value })} />}
              <select aria-label={`Staff for ${line.name}`} value={line.staffId} onChange={(e) => change(line.key, { staffId: e.target.value })}><option value="">No staff</option>{data?.staff.map((person) => <option key={person.id} value={person.id}>{person.full_name}</option>)}
                {line.staffId && !data?.staff.some((person) => person.id === line.staffId) && <option value={line.staffId}>{appointment?.staff_name}</option>}</select>
              {line.booked ? <span /> : <button type="button" className="icon" aria-label={`Remove ${line.name}`} onClick={() => setLines(lines.filter((item) => item.key !== line.key))}>×</button>}
            </div>))}
          <select aria-label="Add an item" value="" disabled={!data} onChange={(e) => add(e.target.value)}>
            <option value="">+ Add a service, product or membership…</option>
            <optgroup label="Services">{data?.services.map((item) => <option key={item.id} value={`service:${item.id}`}>{item.name} · {money(item.price, session.currency_code)}</option>)}</optgroup>
            <optgroup label="Products">{data?.products.map((item) => { const count = item.stock.find((row) => row.branch_id === branch.id)?.quantity ?? 0; return <option key={item.id} value={`product:${item.id}`} disabled={!count}>{item.name} · {money(item.price, session.currency_code)} ({count} left)</option>; })}</optgroup>
            <optgroup label={customerId ? "Memberships and packages" : "Memberships and packages (choose a customer first)"}>{data?.plans.map((item) => <option key={item.id} value={`plan:${item.id}`} disabled={!customerId}>{item.name} · {money(item.price, session.currency_code)}</option>)}</optgroup>
          </select>
          {lines.some((line) => line.kind === "plan") && <p className="muted hint">A plan starts after this sale. Its discounts and prepaid services count from the next sale.</p>}
        </fieldset>
        <div className="columns">
          {mine && mine.points > 0 && Number(mine.point_value) > 0 && <label>Use points ({mine.points} = {money(mine.points * Number(mine.point_value), session.currency_code)})<input type="number" min={0} max={mine.points} step={1} placeholder="0" value={points} onChange={(e) => setPoints(e.target.value)} /></label>}
          {can(session, "billing.adjust") && <label>Discount<span className="joined"><input aria-label="Discount" type="number" min={0} step={moneyStep(session)} placeholder="0" value={discount} onChange={(e) => setDiscount(e.target.value)} /><select aria-label="Discount type" value={discountType} onChange={(e) => setDiscountType(e.target.value)}><option value="amount">{session.currency_code}</option><option value="percent">%</option></select></span></label>}
          <label>Tip<input type="number" min={0} step={moneyStep(session)} placeholder="0" value={tip} onChange={(e) => setTip(e.target.value)} /></label>
          {Number(tip) > 0 && <label>Tip for<select value={tipStaffId} onChange={(e) => setTipStaffId(e.target.value)}><option value="">Not assigned</option>{data?.staff.map((person) => <option key={person.id} value={person.id}>{person.full_name}</option>)}
            {tipStaffId && !data?.staff.some((person) => person.id === tipStaffId) && <option value={tipStaffId}>{appointment?.staff_name}</option>}</select></label>}
        </div>
        <Notice>{asked === wanted && quote.error}</Notice>
        {totals && <dl className="totals">
          <div><dt>Subtotal</dt><dd>{money(totals.subtotal, session.currency_code)}</dd></div>
          <Discounts totals={totals} currency={session.currency_code} />
          {Number(totals.tax) > 0 && <div><dt>Tax</dt><dd>{money(totals.tax, session.currency_code)}</dd></div>}
          {Number(totals.tip) > 0 && <div><dt>Tip</dt><dd>{money(totals.tip, session.currency_code)}</dd></div>}
          <div className="grand"><dt>To pay</dt><dd>{money(totals.due, session.currency_code)}</dd></div>
        </dl>}
        <fieldset>
          <legend>Payment</legend>
          {payments.map((payment, index) => (
            <div className="pay-line" key={payment.key}>
              <select aria-label="Payment method" value={payment.method} onChange={(e) => setPayments(payments.map((item) => (item.key === payment.key ? { ...item, method: e.target.value } : item)))}>{Object.entries(METHODS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select>
              <input type="number" min={0} step={moneyStep(session)} aria-label="Amount paid" placeholder={totals ? (paidUnits[index] / scale).toFixed(session.currency_decimals) : ""} value={payment.amount} onChange={(e) => setPayments(payments.map((item) => (item.key === payment.key ? { ...item, amount: e.target.value } : item)))} />
              {payments.length > 1 ? <button type="button" className="icon" aria-label="Remove payment" onClick={() => setPayments(payments.filter((item) => item.key !== payment.key))}>×</button> : <span />}
            </div>))}
          <button type="button" className="link" disabled={payments.length > 4 || blanks > 0} onClick={() => setPayments([...payments, { key: newKey(), method: "card", amount: "" }])}>+ Split the payment</button>
          {blanks > 0 && payments.length === 1 && <p className="muted hint">Leave the amount empty to pay in full. Enter a smaller amount to split it or leave a balance.</p>}
        </fieldset>
        {totals && unpaid > 0 && <Notice tone="info">{show(unpaid)} will stay unpaid.{!appointment && !customer && " Choose a customer to allow this."}</Notice>}
        {totals && unpaid < 0 && <Notice>The payments are {show(-unpaid)} more than the amount to pay.</Notice>}
        <label>Note<input maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      </SaveForm>
    </Dialog>
  );
}
