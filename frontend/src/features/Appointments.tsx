import { useState } from "react";
import { api } from "../api";
import { Appointment, Branch, Customer, DayPlan, Service, Session, Staff, Chat } from "../types";
import { addDays, can, clock, Dialog, Empty, errorText, longDate, money, Notice, offeredAt, PageHead, priceAt, SaveForm, StarInput, Stars, Status, statusLabel, todayIn, useLoad, WhatsAppLink } from "../ui";
import { Checkout } from "./Checkout";
import { InvoiceDialog } from "./Invoice";
import { CustomerForm, CustomerPage, useDelayed } from "./Customers";

const PIXELS_PER_MINUTE = 1.5;
const minutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));

export function Appointments({ session, branch }: { session: Session; branch: Branch }) {
  const today = todayIn(branch.timezone_id);
  const [day, setDay] = useState(today);
  const [creating, setCreating] = useState<{ staffId: string; time: string } | null>(null);
  const [openId, setOpenId] = useState("");
  const setup = useLoad(async () => {
    const [staff, services] = await Promise.all([api<Staff[]>("/staff"), api<Service[]>("/services")]);
    return { staff: staff.filter((item) => item.branch_id === branch.id), services: services.filter((item) => offeredAt(item, branch.id)).map((item) => ({ ...item, price: priceAt(item, branch.id) })) };
  }, [branch.id]);
  const { data, error, reload } = useLoad(async () => {
    const [items, plan] = await Promise.all([api<Appointment[]>(`/appointments?branch_id=${branch.id}&day=${day}`), api<DayPlan>(`/day-plan?branch_id=${branch.id}&day=${day}`)]);
    return { day, items, plan };
  }, [branch.id, day]);
  const items = data?.day === day ? data.items : null;
  const open = items?.find((item) => item.id === openId);
  const bookable = setup.data?.staff.some((person) => person.active) && setup.data.services.some((service) => service.active);

  return (
    <>
      <PageHead title="Appointments" note={`${branch.name} · times in ${branch.timezone_id}`}>
        <button disabled={!bookable} onClick={() => setCreating({ staffId: "", time: "" })}>New appointment</button>
      </PageHead>
      <Notice>{error || setup.error}</Notice>
      {setup.data && !bookable && <Notice tone="info">To take bookings, add at least one <a href="#services">service</a> and one <a href="#staff">staff member</a> at this branch.</Notice>}
      <div className="day-bar">
        <button className="secondary" aria-label="Previous day" onClick={() => setDay(addDays(day, -1))}>‹</button>
        <button className="secondary" disabled={day === today} onClick={() => setDay(today)}>Today</button>
        <button className="secondary" aria-label="Next day" onClick={() => setDay(addDays(day, 1))}>›</button>
        <input type="date" aria-label="Date" required value={day} onChange={(event) => event.target.value && setDay(event.target.value)} />
        <strong>{longDate(day)}</strong>
      </div>
      {!items || !setup.data ? !(error || setup.error) && <p className="muted" role="status">Loading…</p>
        : <DayView day={day} plan={data!.plan} staff={setup.data.staff} items={items} onOpen={setOpenId} onCreate={(staffId, time) => bookable && setCreating({ staffId, time })} />}
      {creating && setup.data && <NewAppointment session={session} branch={branch} day={day} start={creating} staff={setup.data.staff} services={setup.data.services}
        onClose={() => setCreating(null)} onSaved={(saved) => { setCreating(null); const savedDay = saved.local_start.slice(0, 10); if (savedDay === day) void reload(); else setDay(savedDay); }} />}
      {open && setup.data && <Details session={session} item={open} branch={branch} staff={setup.data.staff} onClose={() => setOpenId("")} onChanged={reload} />}
    </>
  );
}

function DayView({ day, plan, staff, items, onOpen, onCreate }: { day: string; plan: DayPlan; staff: Staff[]; items: Appointment[]; onOpen: (id: string) => void; onCreate: (staffId: string, time: string) => void }) {
  const opening = plan.branch;
  const away = (id: string) => (plan.on_leave.includes(id) ? "On leave" : "Off today");
  const shown = items.filter((item) => !["cancelled", "no_show"].includes(item.status));
  const hidden = items.filter((item) => ["cancelled", "no_show"].includes(item.status));
  const people = staff.filter((person) => person.active || shown.some((item) => item.staff_id === person.id));
  // A person who has since moved to another branch still needs a column for old bookings.
  const columns = [...people.map((person) => ({ id: person.id, name: person.full_name, shift: plan.staff[person.id] ?? undefined })),
    ...[...new Map(shown.filter((item) => !people.some((person) => person.id === item.staff_id)).map((item) => [item.staff_id, item.staff_name]))].map(([id, name]) => ({ id, name, shift: undefined }))];

  if (!opening && !shown.length) return <section className="panel"><Empty title="The branch is closed on this day">{plan.note}</Empty>{hidden.length > 0 && <Dropped items={hidden} onOpen={onOpen} />}</section>;
  const starts = [...(opening ? [minutes(opening.opens)] : []), ...shown.map((item) => minutes(clock(item.local_start)))];
  const ends = [...(opening ? [minutes(opening.closes)] : []), ...shown.map((item) => minutes(clock(item.local_end)))];
  const first = Math.floor(Math.min(...starts) / 60) * 60;
  const last = Math.ceil(Math.max(...ends) / 60) * 60;
  const hours = Array.from({ length: (last - first) / 60 }, (_, index) => first + index * 60);
  const top = (value: number) => (value - first) * PIXELS_PER_MINUTE;

  return (
    <>
      {plan.note && <Notice tone="info">{plan.note}{opening && `: open ${opening.opens} to ${opening.closes}`}</Notice>}
      {columns.length > 0 && (
        <div className="calendar" tabIndex={0} role="region" aria-label={`Calendar for ${longDate(day)}`}>
          <div className="times"><div className="column-head" />{hours.map((hour) => <span key={hour} style={{ height: 60 * PIXELS_PER_MINUTE }}>{String(hour / 60).padStart(2, "0")}:00</span>)}</div>
          {columns.map((person) => {
            const from = opening && person.shift ? Math.max(minutes(opening.opens), minutes(person.shift.opens)) : 0;
            const until = opening && person.shift ? Math.min(minutes(opening.closes), minutes(person.shift.closes)) : 0;
            return (
              <div className="column" key={person.id}>
                <div className="column-head">{person.name}{until <= from && <small>{away(person.id)}</small>}</div>
                <div className="track" style={{ height: top(last), backgroundSize: `100% ${60 * PIXELS_PER_MINUTE}px` }}>
                  {until > from && <button className="free" style={{ top: top(from), height: (until - from) * PIXELS_PER_MINUTE }} tabIndex={-1} aria-label={`Book with ${person.name}`}
                    onClick={(event) => {
                      const at = from + Math.floor((event.clientY - event.currentTarget.getBoundingClientRect().top) / PIXELS_PER_MINUTE / 15) * 15;
                      onCreate(person.id, `${String(Math.floor(at / 60)).padStart(2, "0")}:${String(at % 60).padStart(2, "0")}`);
                    }} />}
                  {shown.filter((item) => item.staff_id === person.id).map((item) => {
                    const start = minutes(clock(item.local_start)), length = minutes(clock(item.local_end)) - start;
                    return (
                      <button key={item.id} className={`booking ${item.status}`} style={{ top: top(start), height: Math.max(length * PIXELS_PER_MINUTE - 2, 20) }} onClick={() => onOpen(item.id)}
                        aria-label={`${clock(item.local_start)} ${item.customer_name}, ${statusLabel(item.status)}`}>
                        <b>{clock(item.local_start)} {item.customer_name}</b>
                        {length >= 30 && <span>{item.services.map((line) => line.name).join(", ")}</span>}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      )}
      {hidden.length > 0 && <section className="panel"><Dropped items={hidden} onOpen={onOpen} /></section>}
    </>
  );
}

function Dropped({ items, onOpen }: { items: Appointment[]; onOpen: (id: string) => void }) {
  return <><h2>Cancelled and no-shows</h2><ul className="history">{items.map((item) => <li key={item.id}>{clock(item.local_start)} <button className="link" onClick={() => onOpen(item.id)}>{item.customer_name}</button> <Status value={item.status} /></li>)}</ul></>;
}

/** Free start times for one staff member and day, checked by the server. */
function SlotPicker({ query, value, onChange }: { query: string; value: string; onChange: (time: string) => void }) {
  const { data, error } = useLoad(async () => ({ query, times: query ? await api<string[]>(`/appointments/slots?${query}`) : [] }), [query]);
  if (!query) return <p className="muted">Choose services and a staff member to see free times.</p>;
  if (error) return <Notice>{error}</Notice>;
  if (data?.query !== query) return <p className="muted" role="status">Checking free times…</p>;
  if (!data.times.length) return <p className="muted">No free time on this day. Try another day or staff member.</p>;
  return (
    <>
      <div className="slots" role="group" aria-label="Free times">{data.times.map((time) => <button type="button" key={time} className={time === value ? "" : "secondary"} aria-pressed={time === value} onClick={() => onChange(time)}>{time}</button>)}</div>
      {value && !data.times.includes(value) && <p className="muted">{value} is not free. Choose one of the times shown.</p>}
    </>
  );
}

function NewAppointment({ session, branch, day, start, staff, services, onClose, onSaved }: {
  session: Session; branch: Branch; day: string; start: { staffId: string; time: string }; staff: Staff[]; services: Service[]; onClose: () => void; onSaved: (saved: Appointment) => void;
}) {
  const [customer, setCustomer] = useState<Customer | null>(null);
  const [serviceIds, setServiceIds] = useState<string[]>([]);
  const [staffId, setStaffId] = useState(start.staffId);
  const [date, setDate] = useState(day < todayIn(branch.timezone_id) ? todayIn(branch.timezone_id) : day);
  const [time, setTime] = useState(start.time);
  const [notes, setNotes] = useState("");
  const chosen = services.filter((service) => serviceIds.includes(service.id));
  const able = staff.filter((person) => person.active && serviceIds.every((id) => person.service_ids.includes(id)));
  const person = able.find((item) => item.id === staffId);
  const scale = 10 ** session.currency_decimals;
  const total = chosen.reduce((sum, service) => sum + Math.round(Number(service.price) * scale), 0) / scale;
  const query = person && chosen.length && date ? new URLSearchParams([["branch_id", branch.id], ["staff_id", person.id], ["day", date], ...serviceIds.map((id) => ["service_ids", id])]).toString() : "";
  return (
    <Dialog title="New appointment" onClose={onClose}>
      <SaveForm label="Book appointment" disabled={!customer || !query || !time} onCancel={onClose} onDone={() => {}} onSave={async () => onSaved(await api<Appointment>("/appointments", "POST", {
        branch_id: branch.id, staff_id: staffId, customer_id: customer!.id, service_ids: serviceIds, local_start: `${date}T${time}`, notes,
      }))}>
        <CustomerPicker value={customer} onChange={setCustomer} />
        <fieldset>
          <legend>Services</legend>
          <div className="checks">{services.filter((service) => service.active).map((service) => (
            <label className="check" key={service.id}><input type="checkbox" checked={serviceIds.includes(service.id)} onChange={(event) => setServiceIds(event.target.checked ? [...serviceIds, service.id] : serviceIds.filter((id) => id !== service.id))} />
              <span>{service.name}<small>{service.duration_minutes} min · {money(service.price, session.currency_code)}</small></span></label>))}
          </div>
        </fieldset>
        <div className="columns">
          <label>Staff member<select required value={person ? staffId : ""} onChange={(event) => setStaffId(event.target.value)}><option value="">Choose…</option>{able.map((item) => <option key={item.id} value={item.id}>{item.full_name}</option>)}</select></label>
          <label>Date<input type="date" required min={todayIn(branch.timezone_id)} value={date} onChange={(event) => setDate(event.target.value)} /></label>
        </div>
        {chosen.length > 0 && !able.length && <Notice tone="info">No staff member offers all of these services. Book them separately, or update the Staff page.</Notice>}
        <fieldset><legend>Time</legend><SlotPicker query={query} value={time} onChange={setTime} /></fieldset>
        <label>Notes<textarea rows={2} maxLength={2000} value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
        {chosen.length > 0 && <p className="total">{chosen.reduce((sum, service) => sum + service.duration_minutes, 0)} minutes · {money(total, session.currency_code)}</p>}
      </SaveForm>
    </Dialog>
  );
}

export function CustomerPicker({ value, onChange, fresh }: { value: Customer | null; onChange: (customer: Customer | null) => void; fresh?: { name: string; phone: string } }) {
  const [search, setSearch] = useState("");
  const [adding, setAdding] = useState(false);
  const text = useDelayed(search);
  const { data, error } = useLoad(() => api<CustomerPage>(`/customers?${new URLSearchParams({ search: text, limit: "6", active_only: "true" })}`), [text]);
  if (value) return <fieldset><legend>Customer</legend><div className="chosen"><span>{value.full_name} <small>{value.phone}</small></span><button type="button" className="link" onClick={() => onChange(null)}>Change</button></div></fieldset>;
  return (
    <fieldset>
      <legend>Customer</legend>
      <input type="search" aria-label="Find a customer" placeholder="Search by name or phone" value={search} onChange={(event) => setSearch(event.target.value)} onKeyDown={(event) => event.key === "Enter" && event.preventDefault()} />
      <Notice>{error}</Notice>
      <div className="options">
        {data?.items.map((item) => <button type="button" className="secondary" key={item.id} onClick={() => onChange(item)}>{item.full_name} <small>{item.phone}</small></button>)}
        <button type="button" className="link" onClick={() => setAdding(true)}>+ New customer</button>
      </div>
      {adding && <CustomerForm customer={null} name={fresh?.name || (/\d/.test(search) ? "" : search)} phone={fresh?.phone} onClose={() => setAdding(false)} onSaved={(saved) => { setAdding(false); onChange(saved); }} />}
    </fieldset>
  );
}

const ACTIONS: Record<string, string> = { confirmed: "Confirm", checked_in: "Check in", completed: "Complete without payment", cancelled: "Cancel appointment", no_show: "No-show" };

/** Ready to send from the salon's own phone. */
function whatsAppText(item: Appointment, salon: string) {
  const start = `Hello ${item.customer_name}, `;
  const visit = `${longDate(item.local_start.slice(0, 10))} at ${clock(item.local_start)}, ${item.services.map((line) => line.name).join(", ")} with ${item.staff_name}`;
  if (item.status === "completed") return `${start}thank you for visiting ${salon}. We hope to see you again soon.`;
  if (item.status === "cancelled") return `${start}your appointment at ${salon} is cancelled: ${visit}. Would you like another time?`;
  if (item.status === "no_show") return `${start}we missed you at ${salon}. Would you like another time?`;
  return `${start}your appointment at ${salon}: ${visit}. Please reply if you need to change it.`;
}

function Details({ session, item, branch, staff, onClose, onChanged }: { session: Session; item: Appointment; branch: Branch; staff: Staff[]; onClose: () => void; onChanged: () => Promise<void> }) {
  const [paying, setPaying] = useState(false);
  const [invoiceId, setInvoiceId] = useState("");
  const billing = can(session, "billing.manage");
  const [moving, setMoving] = useState(false);
  const [confirming, setConfirming] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [notes, setNotes] = useState(item.notes ?? "");

  async function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try { await work(); setConfirming(""); await onChanged(); } catch (problem) { setError(errorText(problem)); }
    setBusy(false);
  }
  const setStatus = (status: string) => run(() => api(`/appointments/${item.id}/status`, "POST", { status }));

  if (invoiceId) return <InvoiceDialog session={session} id={invoiceId} onClose={onClose} onChanged={() => void onChanged()} />;
  if (paying) return <Checkout session={session} branch={branch} appointment={item} onClose={() => setPaying(false)} onSaved={(id) => { setInvoiceId(id); void onChanged(); }} />;
  if (moving) return <Reschedule item={item} branch={branch} staff={staff} onClose={() => setMoving(false)} onSaved={() => { onClose(); void onChanged(); }} />;
  return (
    <Dialog title={item.customer_name} onClose={onClose}>
      <p><Status value={item.status} /> {item.source === "online" && <span className="status">Booked online</span>} {item.customer_average !== null && <Stars value={item.customer_average} />} {item.customer_phone && <a href={`tel:${item.customer_phone}`}>{item.customer_phone}</a>}</p>
      <div className="row">{item.customer_phone && <WhatsAppLink button phone={item.customer_phone} text={whatsAppText(item, session.salon_name)}>Send on WhatsApp</WhatsAppLink>}
        {session.whatsapp && item.customer_phone && can(session, "appointments.manage") && <button className="secondary" onClick={() => run(async () => { const chat = await api<Chat>("/whatsapp/chats", "POST", { customer_id: item.customer_id }); onClose(); window.location.hash = `messages/${chat.id}`; })}>Open messages</button>}</div>
      <dl className="facts">
        <div><dt>When</dt><dd>{longDate(item.local_start.slice(0, 10))}, {clock(item.local_start)} – {clock(item.local_end)}</dd></div>
        <div><dt>With</dt><dd>{item.staff_name}</dd></div>
        <div><dt>Services</dt><dd>{item.services.map((line) => <div key={line.service_id}>{line.name} · {money(line.price, item.currency_code)}</div>)}</dd></div>
        <div><dt>Total</dt><dd>{money(item.total_price, item.currency_code)}</dd></div>
      </dl>
      <label>Notes<textarea rows={2} maxLength={2000} value={notes} onChange={(event) => setNotes(event.target.value)} /></label>
      {notes !== (item.notes ?? "") && <button className="secondary" disabled={busy} onClick={() => run(() => api(`/appointments/${item.id}/notes`, "PUT", { notes }))}>Save notes</button>}
      {item.review_rating && <p>Customer's review: <Stars value={item.review_rating} /> {item.review_comment}</p>}
      {["completed", "no_show"].includes(item.status) && can(session, "customers.manage") && <RateCustomer item={item} onSaved={onChanged} />}
      <Notice>{error}</Notice>
      {confirming ? (
        <div className="confirm" role="alert"><p>{confirming === "cancelled" ? "Cancel this appointment?" : "Record a no-show?"} This frees the time and cannot be undone.</p>
          <div className="form-actions"><button className="secondary" onClick={() => setConfirming("")}>Keep it</button><button className="danger" disabled={busy} onClick={() => setStatus(confirming)}>{confirming === "cancelled" ? "Yes, cancel it" : "Yes, no-show"}</button></div></div>
      ) : (
        <div className="form-actions wrap">
          {billing && item.invoice_id && <button onClick={() => setInvoiceId(item.invoice_id!)}>View invoice</button>}
          {billing && !item.invoice_id && ["checked_in", "completed"].includes(item.status) && <button onClick={() => setPaying(true)}>Take payment</button>}
          {["booked", "confirmed"].includes(item.status) && <button className="secondary" onClick={() => setMoving(true)}>Reschedule</button>}
          {item.next_statuses.map((status) => {
            const risky = status === "cancelled" || status === "no_show";
            if (status === "no_show" && new Date(item.starts_at) > new Date()) return null;
            return <button key={status} className={risky ? "danger-outline" : status === "completed" && billing ? "secondary" : ""} disabled={busy} onClick={() => (risky ? setConfirming(status) : void setStatus(status))}>{ACTIONS[status]}</button>;
          })}
        </div>
      )}
    </Dialog>
  );
}

function Reschedule({ item, branch, staff, onClose, onSaved }: { item: Appointment; branch: Branch; staff: Staff[]; onClose: () => void; onSaved: () => void }) {
  const today = todayIn(branch.timezone_id);
  const able = staff.filter((person) => person.active && item.services.every((line) => person.service_ids.includes(line.service_id)));
  const [staffId, setStaffId] = useState(able.some((person) => person.id === item.staff_id) ? item.staff_id : "");
  const [date, setDate] = useState(item.local_start.slice(0, 10) < today ? today : item.local_start.slice(0, 10));
  const [time, setTime] = useState("");
  const query = staffId && date ? new URLSearchParams({ branch_id: branch.id, staff_id: staffId, day: date, appointment_id: item.id }).toString() : "";
  return (
    <Dialog title={`Reschedule ${item.customer_name}`} onClose={onClose}>
      <SaveForm label="Move appointment" disabled={!query || !time} onCancel={onClose} onDone={onSaved} onSave={() => api(`/appointments/${item.id}/reschedule`, "POST", { staff_id: staffId, local_start: `${date}T${time}` })}>
        <p className="muted">Now: {longDate(item.local_start.slice(0, 10))}, {clock(item.local_start)} with {item.staff_name}</p>
        <div className="columns">
          <label>Staff member<select required value={staffId} onChange={(event) => { setStaffId(event.target.value); setTime(""); }}><option value="">Choose…</option>{able.map((person) => <option key={person.id} value={person.id}>{person.full_name}</option>)}</select></label>
          <label>Date<input type="date" required min={today} value={date} onChange={(event) => { setDate(event.target.value); setTime(""); }} /></label>
        </div>
        <fieldset><legend>New time</legend><SlotPicker query={query} value={time} onChange={setTime} /></fieldset>
      </SaveForm>
    </Dialog>
  );
}

function RateCustomer({ item, onSaved }: { item: Appointment; onSaved: () => Promise<void> }) {
  const [rating, setRating] = useState(item.customer_rating ?? 0);
  const [note, setNote] = useState(item.customer_rating_note ?? "");
  const [problem, setProblem] = useState("");
  const changed = rating !== (item.customer_rating ?? 0) || note !== (item.customer_rating_note ?? "");
  return (
    <div className="rate"><StarInput label="Rate this customer (only your salon sees this)" value={rating} onChange={setRating} />
      {rating > 0 && <input aria-label="Private note about the rating" placeholder="Private note" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />}
      <Notice>{problem}</Notice>
      {rating > 0 && changed && <button className="secondary" onClick={() => api(`/appointments/${item.id}/customer-rating`, "PUT", { rating, note }).then(() => { setProblem(""); return onSaved(); }, (failure) => setProblem(errorText(failure)))}>Save rating</button>}</div>
  );
}
