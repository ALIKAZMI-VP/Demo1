import { useState } from "react";
import { api } from "../api";
import { Branch, Closing, InvoiceSummary, Session } from "../types";
import { can, clock, Dialog, Empty, longDate, METHODS, money, moneyStep, Notice, PageHead, SaveForm, Status, todayIn, useLoad } from "../ui";
import { Checkout } from "./Checkout";
import { InvoiceDialog } from "./Invoice";

const PAGE_SIZE = 25;

export function Sales({ session, branch }: { session: Session; branch: Branch }) {
  const [day, setDay] = useState(todayIn(branch.timezone_id));
  const [number, setNumber] = useState("");
  const [offset, setOffset] = useState(0);
  const [selling, setSelling] = useState(false);
  const [closing, setClosing] = useState(false);
  const [openId, setOpenId] = useState("");
  const query = new URLSearchParams({ branch_id: branch.id, limit: String(PAGE_SIZE), offset: String(offset), ...(Number(number) ? { number } : day ? { day } : {}) }).toString();
  const { data, error, reload } = useLoad(() => api<{ total: number; items: InvoiceSummary[] }>(`/invoices?${query}`), [query]);
  return (
    <>
      <PageHead title="Sales" note={branch.name}>
        <button className="secondary" disabled={!day} onClick={() => setClosing(true)}>Cash count</button>
        <button onClick={() => setSelling(true)}>New sale</button>
      </PageHead>
      <div className="day-bar">
        <label>Day<input type="date" value={day} onChange={(e) => { setDay(e.target.value); setOffset(0); }} /></label>
        <label>Invoice number<input type="number" min={1} placeholder="Any" value={number} onChange={(e) => { setNumber(e.target.value); setOffset(0); }} /></label>
        <button className="link" onClick={() => { setDay(""); setNumber(""); setOffset(0); }}>Show all days</button>
      </div>
      <Notice>{error}</Notice>
      <section className="panel">
        {!data ? !error && <p className="muted" role="status">Loading…</p> : data.items.length === 0 ? <Empty title="No invoices found">Use New sale, or take payment from an appointment.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Invoice</th><th>Time</th><th>Customer</th><th>Status</th><th className="number">Total</th><th className="number">Balance</th></tr></thead>
            <tbody>{data.items.map((item) => (
              <tr key={item.id}><td><button className="link" onClick={() => setOpenId(item.id)}>#{item.number}</button></td><td>{!day || number ? `${item.local_time.slice(0, 10)} ` : ""}{clock(item.local_time)}</td><td>{item.customer_name ?? "Walk-in"}</td>
                <td><Status value={item.status} /></td><td className="number">{money(item.due, item.currency_code)}</td><td className="number">{Number(item.balance) > 0 ? money(item.balance, item.currency_code) : "–"}</td></tr>))}
            </tbody>
          </table></div>
        )}
        {data && data.total > PAGE_SIZE && <div className="pager"><button className="secondary" disabled={!offset} onClick={() => setOffset(offset - PAGE_SIZE)}>Previous</button><span>{offset + 1}–{Math.min(offset + PAGE_SIZE, data.total)} of {data.total}</span><button className="secondary" disabled={offset + PAGE_SIZE >= data.total} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</button></div>}
      </section>
      {selling && <Checkout session={session} branch={branch} onClose={() => setSelling(false)} onSaved={(id) => { setSelling(false); setOpenId(id); void reload(); }} />}
      {openId && <InvoiceDialog session={session} id={openId} onClose={() => setOpenId("")} onChanged={() => void reload()} />}
      {closing && day && <CashCount session={session} branch={branch} day={day} onClose={() => setClosing(false)} />}
    </>
  );
}

function CashCount({ session, branch, day, onClose }: { session: Session; branch: Branch; day: string; onClose: () => void }) {
  const { data, error } = useLoad(() => api<Closing>(`/closings?branch_id=${branch.id}&day=${day}`), [branch.id, day]);
  return <Dialog title={`Cash count, ${longDate(day)}`} onClose={onClose}>{data ? <CashForm session={session} branch={branch} day={day} data={data} onClose={onClose} /> : error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>}</Dialog>;
}

function CashForm({ session, branch, day, data, onClose }: { session: Session; branch: Branch; day: string; data: Closing; onClose: () => void }) {
  const [opening, setOpening] = useState(data.saved ? Number(data.saved.opening_cash).toFixed(session.currency_decimals) : "");
  const [counted, setCounted] = useState(data.saved ? Number(data.saved.counted_cash).toFixed(session.currency_decimals) : "");
  const [note, setNote] = useState(data.saved?.note ?? "");
  const show = (value: string | number) => money(value, session.currency_code);
  const scale = 10 ** session.currency_decimals;
  const expected = Math.round(Number(opening) * scale) + Math.round(Number(data.cash_movement) * scale);
  const difference = Math.round(Number(counted) * scale) - expected;
  const locked = Boolean(data.saved) && !can(session, "billing.adjust");
  return (
    <SaveForm label={data.saved ? "Save again" : "Save cash count"} disabled={locked} onCancel={onClose} onDone={onClose} onSave={() => api("/closings", "POST", { branch_id: branch.id, day, opening_cash: opening, counted_cash: counted, note })}>
      {data.methods.length === 0 ? <p className="muted">No payments on this day.</p> : (
        <table><thead><tr><th>Method</th><th className="number">Received</th><th className="number">Refunded</th></tr></thead><tbody>{data.methods.map((row) => <tr key={row.method}><td>{METHODS[row.method]}</td><td className="number">{show(row.received)}</td><td className="number">{show(row.refunded)}</td></tr>)}</tbody></table>)}
      {data.saved && Number(data.saved.cash_movement) !== Number(data.cash_movement) && <Notice tone="info">Cash payments changed after this count was saved. Count again.</Notice>}
      <div className="columns">
        <label>Cash at the start of the day<input required disabled={locked} type="number" min={0} step={moneyStep(session)} value={opening} onChange={(e) => setOpening(e.target.value)} /></label>
        <label>Cash counted now<input required disabled={locked} type="number" min={0} step={moneyStep(session)} value={counted} onChange={(e) => setCounted(e.target.value)} /></label>
      </div>
      {opening && <p>Cash you should have: <strong>{show(expected / scale)}</strong>{counted && <> · {difference === 0 ? "It matches." : <strong>{show(Math.abs(difference) / scale)} {difference > 0 ? "too much" : "missing"}</strong>}</>}</p>}
      <label>Note<input disabled={locked} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      {locked && <p className="muted">This day is saved. Only a manager or the owner can change it.</p>}
    </SaveForm>
  );
}
