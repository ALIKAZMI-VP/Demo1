import { FormEvent, useState } from "react";
import { publicApi } from "../api";
import { PublicAppointment, PublicSalon } from "../types";
import { addDays, clock, errorText, longDate, money, Notice, StarInput, Stars, Status, todayIn, useLoad, WhatsAppLink } from "../ui";
import { AuthForm } from "./Account";
import { Frame, useCustomer } from "./Site";

function Times({ path, value, onChange }: { path: string; value: string; onChange: (time: string) => void }) {
  const { data, error } = useLoad(async () => ({ path, times: await publicApi<string[]>(path) }), [path]);
  if (error) return <Notice>{error}</Notice>;
  if (data?.path !== path) return <p className="muted" role="status">Checking free times…</p>;
  if (!data.times.length) return <p className="muted">No free time on this day. Please try another day.</p>;
  return <div className="slots" role="group" aria-label="Free times">{data.times.map((time) => <button type="button" key={time} className={time === value ? "" : "secondary"} aria-pressed={time === value} onClick={() => onChange(time)}>{time}</button>)}</div>;
}

export function BookingPage({ slug }: { slug: string }) {
  const base = `/salons/${encodeURIComponent(slug)}`;
  const { data: salon, error } = useLoad(() => publicApi<PublicSalon>(base), [base]);
  const { account, ready } = useCustomer();
  const [wish] = useState(() => new URLSearchParams(window.location.search)); // chosen on the search page
  const [asGuest, setAsGuest] = useState(false);
  const [branchId, setBranchId] = useState(wish.get("branch") ?? "");
  const [serviceIds, setServiceIds] = useState<string[]>(wish.has("service") ? [wish.get("service")!] : []);
  const [staffId, setStaffId] = useState("");
  const [day, setDay] = useState(wish.get("day") ?? "");
  const [time, setTime] = useState(wish.get("time") ?? "");
  const [person, setPerson] = useState({ full_name: "", phone: "", email: "", notes: "" });
  const [onWhatsApp, setOnWhatsApp] = useState(false);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [round, setRound] = useState(0);
  const [booked, setBooked] = useState<PublicAppointment | null>(null);

  if (!salon) return <Frame title="Book an appointment">{error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>}</Frame>;
  if (booked) return <Frame title="You are booked" note={salon.name}><section className="panel"><Summary item={booked} /><p>{account ? "You can see, move or cancel it any time under My appointments." : "Keep this link to see, move or cancel your appointment. We also send it by email if the salon has email switched on."}</p><a className="button" href={`/manage/${booked.manage_token}`}>Open my appointment</a></section></Frame>;

  const branch = salon.branches.find((item) => item.id === branchId) ?? (salon.branches.length === 1 ? salon.branches[0] : undefined);
  const team = salon.staff.filter((item) => item.branch_id === branch?.id);
  const services = salon.services.filter((service) => branch && service.prices[branch.id] !== undefined && team.some((item) => item.service_ids.includes(service.id)));
  const chosen = services.filter((service) => serviceIds.includes(service.id));
  const able = team.filter((item) => chosen.every((service) => item.service_ids.includes(service.id)));
  const today = branch ? todayIn(branch.timezone_id) : "";
  const date = day || today;
  const staff = able.some((item) => item.id === staffId) ? staffId : "";
  const query = branch && chosen.length && able.length ? `${base}/slots?${new URLSearchParams([["branch_id", branch.id], ["day", date], ...(staff ? [["staff_id", staff]] : []), ...chosen.map((service) => ["service_ids", service.id]), ["round", String(round)]])}` : "";
  const scale = 1000;
  const total = chosen.reduce((sum, service) => sum + Math.round(Number(service.prices[branch!.id]) * scale), 0) / scale;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try {
      setBooked(await publicApi<PublicAppointment>(`${base}/bookings`, "POST", { ...(account ? { notes: person.notes } : person), whatsapp_updates: onWhatsApp, branch_id: branch!.id, staff_id: staff || null, service_ids: chosen.map((service) => service.id), local_start: `${date}T${time}` }));
      window.scrollTo(0, 0);
    } catch (failure) {
      setProblem(errorText(failure));
      setTime("");
      setRound(round + 1); // show the times that are free now
    }
    setBusy(false);
  }

  return (
    <Frame title={salon.name} note={<>Book an appointment · <a href={`/salon/${slug}`}>About this salon</a></>}>
      <form onSubmit={submit}>
        {salon.branches.length > 1 && <section className="panel"><h2>Where?</h2><div className="choices">{salon.branches.map((item) => (
          <label className="choice" key={item.id}><input type="radio" name="branch" checked={branch?.id === item.id} onChange={() => { setBranchId(item.id); setServiceIds([]); setStaffId(""); setTime(""); }} /><span>{item.name}<small>{[item.address, item.city].filter(Boolean).join(", ")}</small></span></label>))}</div></section>}
        {branch && <section className="panel"><h2>What would you like?</h2>
          {services.length === 0 && <p className="muted">Nothing can be booked online here yet. Please call the salon{branch.phone && ` on ${branch.phone}`}.</p>}
          <div className="choices">{services.map((service) => (
            <label className="choice" key={service.id}><input type="checkbox" checked={serviceIds.includes(service.id)} onChange={(e) => { setServiceIds(e.target.checked ? [...serviceIds, service.id] : serviceIds.filter((id) => id !== service.id)); setTime(""); }} />
              <span>{service.name}<small>{service.duration_minutes} min{service.description && ` · ${service.description}`}</small></span><b>{money(service.prices[branch.id], salon.currency_code)}</b></label>))}</div>
          {chosen.length > 0 && !able.length && <Notice tone="info">No one does all of these together. Please book them separately.</Notice>}</section>}
        {query && <section className="panel"><h2>When?</h2>
          <div className="columns">
            <label>With<select value={staff} onChange={(e) => { setStaffId(e.target.value); setTime(""); }}><option value="">Anyone who is free</option>{able.map((item) => <option key={item.id} value={item.id}>{item.full_name}</option>)}</select></label>
            <label>Day<input type="date" required min={today} max={addDays(today, salon.window_days)} value={date} onChange={(e) => { setDay(e.target.value); setTime(""); }} /></label>
          </div>
          <div className="spaced"><Times path={query} value={time} onChange={(value) => { setTime(value); setProblem(""); }} /></div>
          <p className="muted hint">Times are local to the salon ({branch!.timezone_id}).</p></section>}
        {time && query && (account || asGuest) && <section className="panel"><h2>Your details</h2><div className="choices">
          {account ? <p>Booking as <strong>{account.full_name}</strong><br />{account.phone} · {account.email}</p> : <>
          <label>Name<input required minLength={2} maxLength={200} autoComplete="name" value={person.full_name} onChange={(e) => setPerson({ ...person, full_name: e.target.value })} /></label>
          <div className="columns">
            <label>Phone<input required type="tel" minLength={5} maxLength={40} autoComplete="tel" value={person.phone} onChange={(e) => setPerson({ ...person, phone: e.target.value })} /></label>
            <label>Email<input required type="email" autoComplete="email" value={person.email} onChange={(e) => setPerson({ ...person, email: e.target.value })} /></label>
          </div>
          </>}
          <label>Anything we should know?<textarea rows={2} maxLength={500} value={person.notes} onChange={(e) => setPerson({ ...person, notes: e.target.value })} /></label>
          {salon.whatsapp_messages && <label className="check"><input type="checkbox" checked={onWhatsApp} onChange={(e) => setOnWhatsApp(e.target.checked)} />Send me messages about this appointment on WhatsApp{account && ` (${account.phone})`}</label>}
          <p><strong>{longDate(date)}, {time}</strong><br />{chosen.map((service) => service.name).join(", ")} · {money(total, salon.currency_code)}<small>Tax may be added. Pay at the salon. You can move or cancel online until {salon.change_notice_hours ? `${salon.change_notice_hours} ${salon.change_notice_hours === 1 ? "hour" : "hours"} before` : "it starts"}.</small></p>
          <button className="wide-button" disabled={busy}>{busy ? "Booking…" : "Book appointment"}</button>
          <p className="muted hint">{salon.name} uses these details to manage your appointment.</p>
        </div></section>}
        <Notice>{problem}</Notice>
      </form>
      {time && query && ready && !account && !asGuest && <section className="panel"><h2>Sign in to book {time}</h2><AuthForm />{salon.guest_booking && <button className="link" onClick={() => setAsGuest(true)}>Book without an account</button>}</section>}
    </Frame>
  );
}

function Summary({ item }: { item: PublicAppointment }) {
  return (
    <dl className="facts">
      <div><dt>When</dt><dd>{longDate(item.local_start.slice(0, 10))}, {clock(item.local_start)} – {clock(item.local_end)}</dd></div>
      <div><dt>Where</dt><dd>{item.branch_name}{item.branch_address && `, ${item.branch_address}`}</dd></div>
      <div><dt>With</dt><dd>{item.staff_name}</dd></div>
      <div><dt>Services</dt><dd>{item.services.join(", ")}</dd></div>
      <div><dt>Price</dt><dd>{money(item.total_price, item.currency_code)}</dd></div>
      {item.branch_phone && <div><dt>Phone</dt><dd><a href={`tel:${item.branch_phone}`}>{item.branch_phone}</a></dd></div>}
      {item.branch_whatsapp && <div><dt>WhatsApp</dt><dd><WhatsAppLink phone={item.branch_whatsapp} text={`Hello ${item.salon_name}, about my appointment on ${longDate(item.local_start.slice(0, 10))} at ${clock(item.local_start)}: `}>Write to the salon</WhatsAppLink></dd></div>}
    </dl>
  );
}

export function ManagePage({ token }: { token: string }) {
  const path = `/manage/${token}`;
  const { data, error, reload } = useLoad(() => publicApi<PublicAppointment>(path), [path]);
  const [mode, setMode] = useState<"" | "move" | "cancel">("");
  const [day, setDay] = useState("");
  const [time, setTime] = useState("");
  const [problem, setProblem] = useState("");
  const [done, setDone] = useState("");
  const [busy, setBusy] = useState(false);
  if (!data) return <Frame title="Your appointment">{error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>}</Frame>;
  const today = todayIn(data.timezone_id);
  const date = day || data.local_start.slice(0, 10);

  async function run(action: string, body: object, message: string) {
    setBusy(true);
    setProblem("");
    try { await publicApi(`${path}/${action}`, "POST", body); setDone(message); setMode(""); setTime(""); } catch (failure) { setProblem(errorText(failure)); }
    await reload();
    setBusy(false);
  }

  return (
    <Frame title="Your appointment" note={data.salon_name}>
      {done && <Notice tone="info">{done}</Notice>}
      <section className="panel">
        <Status value={data.status} /><Summary item={data} />
        <Notice>{problem || error}</Notice>
        {data.can_change && !mode && <div className="form-actions"><button className="danger-outline" onClick={() => setMode("cancel")}>Cancel appointment</button><button onClick={() => { setMode("move"); setDone(""); }}>Change the time</button></div>}
        {data.can_change && mode === "cancel" && <div className="confirm" role="alert"><p>Cancel this appointment? This cannot be undone.</p><div className="form-actions"><button className="secondary" onClick={() => setMode("")}>Keep it</button><button className="danger" disabled={busy} onClick={() => run("cancel", {}, "Your appointment is cancelled.")}>Yes, cancel it</button></div></div>}
        {data.can_change && mode === "move" && <div className="choices">
          <label>New day<input type="date" min={today} max={addDays(today, data.window_days)} value={date} onChange={(e) => { setDay(e.target.value); setTime(""); }} /></label>
          <Times path={`${path}/slots?day=${date}`} value={time} onChange={setTime} />
          <div className="form-actions"><button className="secondary" onClick={() => setMode("")}>Keep the old time</button><button disabled={busy || !time} onClick={() => run("move", { local_start: `${date}T${time}` }, "Your appointment has a new time.")}>Move appointment</button></div></div>}
        {!data.can_change && ["booked", "confirmed"].includes(data.status) && <p className="muted">It is too late to change this online. Please call the salon{data.branch_phone && ` on ${data.branch_phone}`}.</p>}
        {data.can_review && <Rate item={data} path={path} onSaved={reload} />}
        {data.status === "cancelled" && <a href={`/book/${data.salon_slug}`}>Book a new appointment</a>}
      </section>
    </Frame>
  );
}

function Rate({ item, path, onSaved }: { item: PublicAppointment; path: string; onSaved: () => Promise<void> }) {
  const [rating, setRating] = useState(item.review_rating ?? 0);
  const [comment, setComment] = useState(item.review_comment ?? "");
  const [editing, setEditing] = useState(!item.review_rating);
  const [problem, setProblem] = useState("");
  if (!editing) return <div><h2>Your review</h2><Stars value={item.review_rating} />{item.review_comment && <p className="keep-lines">{item.review_comment}</p>}{item.review_reply && <p className="note"><strong>Answer from the salon:</strong> {item.review_reply}</p>}<button className="link" onClick={() => setEditing(true)}>Change my review</button></div>;
  async function submit(event: FormEvent) {
    event.preventDefault();
    try { await publicApi(`${path}/review`, "POST", { rating, comment }); await onSaved(); setEditing(false); } catch (failure) { setProblem(errorText(failure)); }
  }
  return (
    <form onSubmit={submit}><StarInput label="How was your visit?" value={rating} onChange={setRating} />
      <label>Tell others about it<textarea rows={3} maxLength={1000} value={comment} onChange={(e) => setComment(e.target.value)} /></label>
      <p className="muted hint">Shown on the salon's page with your first name.</p><Notice>{problem}</Notice><div><button disabled={!rating}>Save review</button></div></form>
  );
}
