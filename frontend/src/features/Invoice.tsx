import { useState } from "react";
import { api, newKey } from "../api";
import { Invoice, Quote, Session } from "../types";
import { can, Dialog, METHODS, money, moneyStep, Notice, SaveForm, Status, useLoad } from "../ui";

export function InvoiceDialog({ session, id, onClose, onChanged }: { session: Session; id: string; onClose: () => void; onChanged: () => void }) {
  const { data, error, reload } = useLoad(() => api<Invoice>(`/invoices/${id}`), [id]);
  const [action, setAction] = useState<"payment" | "refund" | "void" | null>(null);
  if (!data) return <Dialog title="Invoice" onClose={onClose}>{error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>}</Dialog>;
  if (action) return <InvoiceAction session={session} invoice={data} action={action} onClose={() => setAction(null)} onSaved={() => { setAction(null); void reload(); onChanged(); }} />;
  const adjust = can(session, "billing.adjust");
  const net = Number(data.paid) - Number(data.refunded);
  return (
    <Dialog title={`Invoice #${data.number}`} onClose={onClose}>
      <Receipt invoice={data} />
      <Notice>{error}</Notice>
      <div className="form-actions wrap">
        {adjust && data.status !== "void" && net === 0 && <button className="danger-outline" onClick={() => setAction("void")}>Void</button>}
        {adjust && data.status !== "void" && net > 0 && <button className="danger-outline" onClick={() => setAction("refund")}>Refund</button>}
        {Number(data.balance) > 0 && <button onClick={() => setAction("payment")}>Take payment</button>}
        <button className={Number(data.balance) > 0 ? "secondary" : ""} onClick={() => window.print()}>Print receipt</button>
      </div>
    </Dialog>
  );
}

/** Splits the total discount into what the membership, the points and the salon gave. */
export function Discounts({ totals, currency }: { totals: Pick<Quote, "discount" | "member_discount" | "points_value">; currency: string }) {
  const other = Number((Number(totals.discount) - Number(totals.member_discount) - Number(totals.points_value)).toFixed(3));
  const rows: [string, number][] = [["Member discount", Number(totals.member_discount)], ["Discount", other], ["Points used", Number(totals.points_value)]];
  return <>{rows.filter(([, amount]) => amount > 0).map(([label, amount]) => <div key={label}><dt>{label}</dt><dd>−{money(amount, currency)}</dd></div>)}</>;
}

function Receipt({ invoice }: { invoice: Invoice }) {
  const show = (value: string) => money(value, invoice.currency_code);
  const taxes = new Map<string, number>();
  for (const line of invoice.lines) {
    if (line.tax_name && Number(line.tax)) {
      const label = `${line.tax_name} ${Number(line.tax_percent)}%${line.tax_inclusive ? " (in price)" : ""}`;
      taxes.set(label, (taxes.get(label) ?? 0) + Number(line.tax));
    }
  }
  return (
    <div className="receipt">
      <header><strong>{invoice.salon_name}</strong><span>{invoice.branch_name}</span>{invoice.branch_address && <span>{invoice.branch_address}</span>}{invoice.branch_phone && <span>{invoice.branch_phone}</span>}</header>
      <p>Invoice #{invoice.number} · {invoice.local_time.replace("T", " ")} <Status value={invoice.status} />{invoice.customer_name && <><br />Customer: {invoice.customer_name}</>}</p>
      {invoice.void_reason && <p>Voided: {invoice.void_reason}</p>}
      <table><tbody>{invoice.lines.map((line, index) => (
        <tr key={index}><td>{line.name}<small>{line.quantity} × {show(line.unit_price)}</small></td><td className="number">{show(String(Number(line.unit_price) * line.quantity))}</td></tr>))}</tbody></table>
      <dl className="totals">
        <div><dt>Subtotal</dt><dd>{show(invoice.subtotal)}</dd></div>
        <Discounts totals={invoice} currency={invoice.currency_code} />
        {[...taxes].map(([label, amount]) => <div key={label}><dt>{label}</dt><dd>{money(amount.toFixed(3), invoice.currency_code)}</dd></div>)}
        {Number(invoice.tip) > 0 && <div><dt>Tip</dt><dd>{show(invoice.tip)}</dd></div>}
        <div className="grand"><dt>Total</dt><dd>{show(invoice.due)}</dd></div>
        {invoice.payments.map((payment) => <div key={payment.id}><dt>{payment.kind === "refund" ? "Refund" : "Paid"}, {METHODS[payment.method]}<small>{payment.local_time.replace("T", " ")}{payment.note && ` · ${payment.note}`}</small></dt><dd>{payment.kind === "refund" && "−"}{show(payment.amount)}</dd></div>)}
        {Number(invoice.balance) > 0 && <div className="grand"><dt>Still to pay</dt><dd>{show(invoice.balance)}</dd></div>}
      </dl>
      {invoice.points_earned > 0 && <p>Points earned: {invoice.points_earned}</p>}
      {invoice.note && <p>{invoice.note}</p>}
    </div>
  );
}

function InvoiceAction({ session, invoice, action, onClose, onSaved }: { session: Session; invoice: Invoice; action: "payment" | "refund" | "void"; onClose: () => void; onSaved: () => void }) {
  const [key] = useState(newKey);
  const most = action === "payment" ? Number(invoice.balance) : Number(invoice.paid) - Number(invoice.refunded);
  const [method, setMethod] = useState(invoice.payments[0]?.method ?? "cash");
  const [amount, setAmount] = useState(most.toFixed(session.currency_decimals));
  const [reason, setReason] = useState("");
  const names = { payment: "Take payment", refund: "Refund", void: "Void invoice" };
  return (
    <Dialog title={`${names[action]} · #${invoice.number}`} onClose={onClose}>
      <SaveForm label={names[action]} onCancel={onClose} onDone={onSaved} onSave={() => action === "void"
        ? api(`/invoices/${invoice.id}/void`, "POST", { reason })
        : api(`/invoices/${invoice.id}/${action}s`, "POST", { method, amount, idempotency_key: key, ...(action === "refund" ? { reason } : {}) })}>
        {action === "void" ? <p>This cancels the invoice and puts its products back in stock. It cannot be undone.</p> : (
          <div className="columns">
            <label>Method<select value={method} onChange={(e) => setMethod(e.target.value)}>{Object.entries(METHODS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
            <label>Amount<input required type="number" min={moneyStep(session)} max={most.toFixed(session.currency_decimals)} step={moneyStep(session)} value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
          </div>)}
        {action !== "payment" && <label>Reason<input required minLength={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} /></label>}
        {action === "refund" && <p className="muted">This records money you give back. If a product came back too, add it on the Products page under Stock. A membership or package stays active until you cancel it in the customer's History.</p>}
      </SaveForm>
    </Dialog>
  );
}
