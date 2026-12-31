import { api } from "../api";
import { Branch, Dashboard, Session } from "../types";
import { can, clock, Empty, longDate, money, Notice, PageHead, Status, useLoad } from "../ui";

export function DashboardPage({ session, branch }: { session: Session; branch: Branch }) {
  const { data, error } = useLoad(() => api<Dashboard>(`/dashboard?branch_id=${branch.id}`), [branch.id]);
  if (!data) return error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>;

  const waiting = data.today.filter((item) => ["booked", "confirmed", "checked_in"].includes(item.status));
  const setup = [
    { done: data.services > 0, text: "Add your services and prices", page: "services" },
    { done: data.staff > 0, text: "Add your staff and their working hours", page: "staff" },
    { done: data.customers > 0, text: "Add your first customer", page: "customers" },
  ];
  return (
    <>
      <PageHead title={`Welcome, ${session.user_name}`} note={`${branch.name} · ${longDate(data.date)}`}>
        {can(session, "appointments.manage") && <a className="button" href="#appointments">Open calendar</a>}
      </PageHead>
      <Notice>{error}</Notice>
      <div className="stats">
        <div><span>Appointments today</span><strong>{data.today.filter((item) => !["cancelled", "no_show"].includes(item.status)).length}</strong></div>
        <div><span>Still to serve</span><strong>{waiting.length}</strong></div>
        <div><span>Booked value today</span><strong>{money(data.booked_value, session.currency_code)}</strong></div>
        <div><span>Money received today</span><strong>{money(data.received, session.currency_code)}</strong></div>
      </div>
      {data.low_stock.length > 0 && <Notice tone="info">Low stock: {data.low_stock.join(", ")}. <a href="#products">Open products</a></Notice>}
      {setup.some((step) => !step.done) && (
        <section className="panel">
          <h2>Finish setting up</h2>
          <ul className="setup">{setup.map((step) => <li key={step.page} className={step.done ? "done" : ""}>{step.done ? "✓ " : ""}<a href={`#${step.page}`}>{step.text}</a></li>)}</ul>
          <p className="muted">Also check your opening hours under <a href="#branches">Branches</a>. They start as 09:00 to 21:00 every day.</p>
        </section>
      )}
      <section className="panel">
        <h2>Today's appointments</h2>
        {data.today.length === 0 ? <Empty title="Nothing booked today" /> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Time</th><th>Customer</th><th>Services</th><th>Staff</th><th>Status</th></tr></thead>
            <tbody>{data.today.map((item) => (
              <tr key={item.id}>
                <td>{clock(item.local_start)}</td><td>{item.customer_name}</td>
                <td>{item.services.map((line) => line.name).join(", ")}</td><td>{item.staff_name}</td><td><Status value={item.status} /></td>
              </tr>))}
            </tbody>
          </table></div>
        )}
      </section>
      <p className="muted">{data.services} services · {data.staff} staff · {data.customers} customers</p>
    </>
  );
}
