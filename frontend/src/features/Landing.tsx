import { FormEvent, useEffect, useState } from "react";
import { publicApi } from "../api";
import { APP } from "../brand";
import { errorText, Notice, WhatsAppLink } from "../ui";

const FEATURES = [
  ["Appointments without clashes", "A day calendar for every stylist. The same person can never be booked twice, even when two people click at the same moment."],
  ["WhatsApp, where your customers already are", "Send a booking with one tap. Connect your business number to get messages, reminders and staff alerts in one place."],
  ["Online booking, day and night", "Customers find your salon, see free times and book from their phone. They can also move or cancel, by your rules."],
  ["Sales and daily cash", "Invoices, split payments, tips, discounts, refunds and an end-of-day cash count that shows what is missing."],
  ["Staff who know their day", "Each person sees their own appointments, clocks in, asks for leave and earns commission that is worked out for you."],
  ["Reports you can act on", "Sales by day, service and staff member, product stock, memberships and loyalty points. Download them for Excel."],
];
const ROLES = [
  ["/login/manager", "Salon manager", "For owners, managers and the front desk. Calendar, sales, staff, reports and settings."],
  ["/login/staff", "Staff", "For stylists, beauticians and therapists. My appointments, messages, attendance and leave."],
  ["/login/customer", "Customer", "Book a salon, and see, move or cancel my appointments."],
];

export function Landing() {
  const [whatsApp, setWhatsApp] = useState("");
  useEffect(() => { document.title = `${APP} · Salon and beauty parlor software`; }, []);
  useEffect(() => { publicApi<{ whatsapp: string | null }>("/contact").then((data) => setWhatsApp(data.whatsapp ?? ""), () => {}); }, []);
  const hello = `Hello, I would like to know more about ${APP} for my salon.`;
  return (
    <div className="landing">
      <header className="land-top"><div className="land-in">
        <a className="land-brand" href="/">{APP}</a>
        <nav aria-label="Main"><a href="/find">Find a salon</a><a href="/account">My bookings</a><a className="minor" href="#features">Features</a><a className="minor" href="#about">About</a><a className="minor" href="#contact">Contact</a><a className="button" href="#login">Sign in</a></nav>
      </div></header>
      <main>
        <section className="land-hero"><div className="land-in">
          <div>
            <h1>Run your whole salon from one calendar</h1>
            <p>{APP} keeps appointments, WhatsApp messages, staff and daily cash together, for salons and beauty parlors of any size.</p>
            <div className="land-actions"><a className="button light" href="#contact">Ask for a demo</a>{whatsApp && <WhatsAppLink button phone={whatsApp} text={hello}>Chat on WhatsApp</WhatsAppLink>}</div>
          </div>
          <Example />
        </div></section>

        <section className="land-login" id="login" aria-labelledby="login-title"><div className="land-in">
          <h2 id="login-title">Sign in</h2>
          <div className="land-doors">{ROLES.map(([href, title, note]) => <a key={href} href={href}><strong>{title}</strong><span>{note}</span></a>)}</div>
          <div className="land-customers"><div><strong>Looking for a salon?</strong><span>See free times near you and book. No phone call needed.</span></div>
            <div className="land-actions"><a className="button" href="/find">Find a salon</a><a className="button secondary" href="/account">My bookings</a></div></div>
          <p>Do you own a salon? <a href="/signup">Create your salon</a>.</p>
        </div></section>

        <section className="land-in land-features" id="features">
          <h2>What it does for your salon</h2>
          <dl>{FEATURES.map(([title, text]) => <div key={title}><dt>{title}</dt><dd>{text}</dd></div>)}</dl>
        </section>

        <section className="land-about" id="about"><div className="land-in">
          <h2>About {APP}</h2>
          <div>
            <p>Most salons run on a paper diary, a phone full of messages and a cash drawer nobody has time to count. {APP} replaces all three with one program that the front desk, the stylists and the owner share.</p>
            <p>It works in the browser on a computer, tablet or phone, with nothing to install. One owner can run several branches, each with its own hours, prices and team.</p>
            <p>Every salon's customers, prices and money are kept apart from every other salon's. Staff see only what their work needs.</p>
          </div>
        </div></section>

        <section className="land-in land-contact" id="contact">
          <div>
            <h2>Contact us</h2>
            <p>Tell us about your salon and what you need. We can show you {APP} with your own services and staff.</p>
            {whatsApp && <p>Prefer to talk? Write or call<br /><WhatsAppLink phone={whatsApp} text={hello}>WhatsApp {whatsApp}</WhatsAppLink><br /><a href={`tel:${whatsApp}`}>Call {whatsApp}</a></p>}
          </div>
          <ContactForm whatsApp={whatsApp} />
        </section>
      </main>
      <footer className="land-foot"><div className="land-in"><span>© {new Date().getFullYear()} {APP}</span><nav aria-label="Footer"><a href="/find">Find a salon</a><a href="/account">My bookings</a><a href="/signup">Create your salon</a><a href="/login/admin">Super admin</a></nav></div></footer>
    </div>
  );
}

function ContactForm({ whatsApp }: { whatsApp: string }) {
  const empty = { name: "", phone: "", email: "", salon: "", message: "", website: "" };
  const [form, setForm] = useState(empty);
  const [sent, setSent] = useState(false);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setProblem("");
    try { await publicApi("/contact", "POST", form); setSent(true); setForm(empty); } catch (failure) { setProblem(errorText(failure)); }
    setBusy(false);
  }
  if (sent) return <section className="panel" role="status"><h3>Thank you. We have your message.</h3><p>We will answer on the phone number or email you gave.</p><button className="secondary" onClick={() => setSent(false)}>Write another message</button></section>;
  const text = [`Hello, I am ${form.name || "…"}${form.salon && ` from ${form.salon}`}.`, form.message].filter(Boolean).join("\n");
  return (
    <form className="panel" onSubmit={submit}>
      <div className="columns">
        <label>Your name<input required minLength={2} maxLength={200} autoComplete="name" value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>
        <label>Salon name<input maxLength={200} autoComplete="organization" value={form.salon} onChange={(e) => set({ salon: e.target.value })} /></label>
        <label>Phone or WhatsApp<input type="tel" maxLength={40} autoComplete="tel" required={!form.email} value={form.phone} onChange={(e) => set({ phone: e.target.value })} /></label>
        <label>Email<input type="email" autoComplete="email" required={!form.phone} value={form.email} onChange={(e) => set({ email: e.target.value })} /></label>
      </div>
      <label>Message<textarea required minLength={5} maxLength={3000} rows={5} value={form.message} onChange={(e) => set({ message: e.target.value })} /></label>
      <label className="hidden" aria-hidden="true">Leave this empty<input tabIndex={-1} autoComplete="off" value={form.website} onChange={(e) => set({ website: e.target.value })} /></label>
      <Notice>{problem}</Notice>
      <div className="land-actions"><button disabled={busy}>{busy ? "Sending…" : "Send message"}</button>{whatsApp && form.message.trim() && <WhatsAppLink button phone={whatsApp} text={text}>Send on WhatsApp instead</WhatsAppLink>}</div>
      <p className="muted hint">We use these details only to answer you.</p>
    </form>
  );
}

/** A drawing of the calendar with made-up names. */
function Example() {
  const people: [string, [string, string, number, number, string][]][] = [
    ["Hina", [["10:00", "Bridal makeup", 0, 3, "a"], ["13:30", "Hair color", 3.5, 2, "b"]]],
    ["Sara", [["10:30", "Haircut", 0.5, 1, "b"], ["12:00", "Facial", 2, 1.5, "c"], ["14:30", "Manicure", 4.5, 1, "a"]]],
    ["Nida", [["11:00", "Threading", 1, 0.8, "c"], ["12:30", "Keratin", 2.5, 2.6, "a"]]],
  ];
  return (
    <figure className="land-example" aria-label="Example of a day calendar for three staff members, with a WhatsApp booking message">
      <div className="ex-cal" aria-hidden="true">{people.map(([name, visits]) => <div key={name}><b>{name}</b><div className="ex-track">{visits.map(([time, what, top, length, tone]) => <span key={time} className={tone} style={{ top: `${(top / 5.6) * 100}%`, height: `calc(${(length / 5.6) * 100}% - 4px)` }}><i>{time}</i>{what}</span>)}</div></div>)}</div>
      <div className="ex-chat" aria-hidden="true"><p>Hello Ayesha, your appointment is booked for Friday, 15:00. Haircut with Sara.</p><p>Thank you, see you then!</p></div>
    </figure>
  );
}
