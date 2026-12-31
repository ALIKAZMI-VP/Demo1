import { useState } from "react";
import { api, download } from "../api";
import { Branch, SalesReport, Session } from "../types";
import { addDays, Empty, errorText, METHODS, money, Notice, PageHead, todayIn, useLoad } from "../ui";

export function Reports({ session, branches }: { session: Session; branches: Branch[] }) {
  const today = todayIn(session.timezone_id);
  const [start, setStart] = useState(`${today.slice(0, 8)}01`);
  const [end, setEnd] = useState(today);
  const [branchId, setBranchId] = useState("");
  const [problem, setProblem] = useState("");
  const query = new URLSearchParams({ start, end, ...(branchId ? { branch_id: branchId } : {}) }).toString();
  const { data, error } = useLoad(async () => (start && end ? api<SalesReport>(`/reports/sales?${query}`) : null), [query]);
  const show = (value: string) => money(value, session.currency_code);
  const period = (from: string, until = today) => { setStart(from); setEnd(until); };
  const lastMonthEnd = addDays(`${today.slice(0, 8)}01`, -1);
  const rate = (count: number) => (data?.appointments ? ` (${Math.round((count / data.appointments) * 100)}%)` : "");
  return (
    <>
      <PageHead title="Reports" note="Sales, staff and appointments for any period up to a year.">
        <button className="secondary" onClick={() => download(`/reports/sales.csv?${query}`, `sales-${start}-to-${end}.csv`).then(() => setProblem(""), (failure) => setProblem(errorText(failure)))}>Download for Excel (CSV)</button>
      </PageHead>
      <div className="day-bar">
        <label>From<input type="date" value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <label>To<input type="date" value={end} onChange={(e) => setEnd(e.target.value)} /></label>
        {branches.length > 1 && <label>Branch<select value={branchId} onChange={(e) => setBranchId(e.target.value)}><option value="">All branches</option>{branches.map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}</select></label>}
        <button className="link" onClick={() => period(today)}>Today</button><button className="link" onClick={() => period(addDays(today, -6))}>Last 7 days</button>
        <button className="link" onClick={() => period(`${today.slice(0, 8)}01`)}>This month</button><button className="link" onClick={() => period(`${lastMonthEnd.slice(0, 8)}01`, lastMonthEnd)}>Last month</button>
      </div>
      <Notice>{error || problem}</Notice>
      {!data ? !error && <p className="muted" role="status">Loading…</p> : !error && <>
        <div className="stats">
          <div><span>Sales before tax</span><strong>{show(data.net_sales)}</strong><small>{data.invoices} invoices</small></div>
          <div><span>Tax</span><strong>{show(data.tax)}</strong></div>
          <div><span>Discounts given</span><strong>{show(data.discounts)}</strong></div>
          <div><span>Tips</span><strong>{show(data.tips)}</strong></div>
          <div><span>Refunds</span><strong>{show(data.refunds)}</strong><small>Not taken off sales</small></div>
          <div><span>Still unpaid</span><strong>{show(data.unpaid)}</strong></div>
        </div>
        <section className="panel"><h2>Sales by day</h2><DayBars rows={data.by_day} show={show} /></section>
        <div className="cards wide">
          <Table title="Services and products" heads={["Item", "Sold", "Sales"]} rows={data.by_item.map((row) => [row.name, row.count, show(row.amount)])} />
          <Table title="Staff" heads={["Name", "Items", "Sales", "Tips", "Commission"]} rows={data.by_staff.map((row) => [row.name, row.count, show(row.amount), show(row.tips), show(row.commission)])} />
          <Table title="Money received, less refunds" heads={["Method", "Payments", "Amount"]} rows={data.by_method.map((row) => [METHODS[row.name], row.count, show(row.amount)])} />
          <Table title="Appointments" heads={["Result", "Count"]} rows={data.appointments ? [["All", data.appointments], ["Completed", `${data.completed}${rate(data.completed)}`], ["Cancelled", `${data.cancelled}${rate(data.cancelled)}`], ["No-show", `${data.no_shows}${rate(data.no_shows)}`]] : []} />
        </div>
      </>}
    </>
  );
}

function DayBars({ rows, show }: { rows: SalesReport["by_day"]; show: (value: string) => string }) {
  const most = Math.max(...rows.map((row) => Number(row.amount)));
  if (most <= 0) return <Empty title="No sales in this period" />;
  return (
    <>
      <div className="bars" role="img" aria-label={`Sales by day. The best day was ${show(String(most))}.`}>
        {rows.map((row) => <div key={row.name} title={`${row.name}: ${show(row.amount)}, ${row.count} invoices`}><i style={{ height: `${(Number(row.amount) / most) * 100}%` }} /></div>)}
      </div>
      <div className="bars-foot"><span>{rows[0].name}</span><span>Best day: {show(String(most))}</span><span>{rows[rows.length - 1].name}</span></div>
    </>
  );
}

function Table({ title, heads, rows }: { title: string; heads: string[]; rows: (string | number)[][] }) {
  return <section className="panel"><h2>{title}</h2>{rows.length === 0 ? <Empty title="Nothing in this period" /> : <div className="table-wrap"><table>
    <thead><tr>{heads.map((head, index) => <th key={head} className={index ? "number" : ""}>{head}</th>)}</tr></thead>
    <tbody>{rows.map((row, at) => <tr key={at}>{row.map((cell, index) => <td key={index} className={index ? "number" : ""}>{cell}</td>)}</tr>)}</tbody></table></div>}</section>;
}
