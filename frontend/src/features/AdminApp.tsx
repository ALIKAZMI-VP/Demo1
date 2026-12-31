import { useState } from "react";
import { api } from "../api";
import { Enquiry, PlatformSummary } from "../types";
import { Empty, errorText, Notice, PageHead, Status, useEvery, useLoad, WhatsAppLink } from "../ui";

export function AdminOverview() {
  const { data, error } = useLoad(() => api<PlatformSummary>("/platform/summary"), []);
  return (
    <>
      <PageHead title="All salons at a glance" />
      <Notice>{error}</Notice>
      {!data ? !error && <p className="muted" role="status">Loading…</p> : <>
        <div className="stats">
          <div><span>Active salons</span><strong>{data.active}</strong></div>
          <div><span>Suspended salons</span><strong>{data.suspended}</strong></div>
          <div><span>New salons, last 30 days</span><strong>{data.new_this_month}</strong></div>
          <div><span>Appointments booked, last 30 days</span><strong>{data.appointments}</strong></div>
        </div>
        <section className="panel"><h2>To do</h2>{data.new_enquiries ? <p><a href="#enquiries">{data.new_enquiries} {data.new_enquiries === 1 ? "message" : "messages"} from the front page to answer</a></p> : <p className="muted">No new messages from the front page.</p>}<p><a href="#salons">Manage salons</a></p></section>
      </>}
    </>
  );
}

export function Enquiries({ onChange }: { onChange: () => void }) {
  const { data, error, reload } = useLoad(() => api<Enquiry[]>("/platform/enquiries"), []);
  const [removing, setRemoving] = useState("");
  const [problem, setProblem] = useState("");
  useEvery(60, reload);
  async function run(work: () => Promise<unknown>) {
    try { await work(); setProblem(""); setRemoving(""); await reload(); onChange(); } catch (failure) { setProblem(errorText(failure)); }
  }
  return (
    <>
      <PageHead title="Messages from the front page" note="Also sent to your email address when email is set up." />
      <Notice>{error || problem}</Notice>
      {!data ? !error && <p className="muted" role="status">Loading…</p> : data.length === 0 ? <section className="panel"><Empty title="No messages yet">What visitors write in the contact form appears here.</Empty></section> : data.map((item) => (
        <section className="panel" key={item.id}>
          <h2>{item.name}{item.salon && `, ${item.salon}`} <Status value={item.status} /></h2>
          <p className="keep-lines">{item.message}</p>
          <p className="muted">{new Date(item.created_at).toLocaleString("en-GB")}{item.phone && <> · <a href={`tel:${item.phone}`}>{item.phone}</a></>}{item.email && <> · <a href={`mailto:${item.email}`}>{item.email}</a></>}</p>
          {removing === item.id ? <div className="confirm"><p>Delete this message? This cannot be undone.</p><div className="form-actions"><button className="secondary" onClick={() => setRemoving("")}>Keep it</button><button className="danger" onClick={() => run(() => api(`/platform/enquiries/${item.id}`, "DELETE"))}>Yes, delete it</button></div></div>
            : <div className="row">{item.phone && <WhatsAppLink button phone={international(item.phone)} text={`Hello ${item.name}, thank you for your message.`}>Answer on WhatsApp</WhatsAppLink>}
              <button className="secondary" onClick={() => run(() => api(`/platform/enquiries/${item.id}`, "PUT", { status: item.status === "new" ? "done" : "new" }))}>{item.status === "new" ? "Mark as answered" : "Mark as new"}</button>
              <button className="link" onClick={() => setRemoving(item.id)}>Delete</button></div>}
        </section>))}
    </>
  );
}

/** Visitors often leave out the country code. A number that starts with one 0 is taken as Pakistani. */
function international(phone: string) {
  const digits = phone.replace(/\D/g, "");
  return digits.startsWith("00") ? digits.slice(2) : digits.startsWith("0") ? `92${digits.slice(1)}` : digits;
}
