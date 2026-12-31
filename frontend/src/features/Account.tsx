import { FormEvent, useState } from "react";
import { customerApi, customerSignedIn, publicApi } from "../api";
import { PublicAppointment } from "../types";
import { clock, Empty, errorText, longDate, Notice, Stars, Status, useLoad } from "../ui";
import { Frame, useCustomer } from "./Site";

/** Sign in or create an account. Stays on the page, so a half-made booking is kept. */
export function AuthForm({ start = "in" }: { start?: "in" | "up" }) {
  const { reload } = useCustomer();
  const [mode, setMode] = useState(start);
  const [form, setForm] = useState({ full_name: "", email: "", phone: "", password: "" });
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  async function submit(event: FormEvent) {
    event.preventDefault();
    event.stopPropagation();
    setBusy(true);
    setMessage(null);
    try {
      const reply = mode === "in"
        ? await customerApi<{ access_token: string }>("/account/login", "POST", { email: form.email, password: form.password })
        : await customerApi<{ status: string; access_token: string | null }>("/account/signup", "POST", form);
      if (reply.access_token) { customerSignedIn(reply.access_token); await reload(); return; }
      setMode("in");
      setMessage({ text: `We sent a link to ${form.email}. Open it to confirm your address, then sign in here.`, ok: true });
    } catch (failure) { setMessage({ text: errorText(failure), ok: false }); }
    setBusy(false);
  }
  async function resend() {
    try { await customerApi("/account/resend", "POST", { email: form.email }); setMessage({ text: "If this address still needs confirming, a new link is on its way.", ok: true }); } catch (failure) { setMessage({ text: errorText(failure), ok: false }); }
  }
  return (
    <form onSubmit={submit}>
      <div className="tabs" role="group" aria-label="Account"><button type="button" aria-pressed={mode === "in"} onClick={() => setMode("in")}>I have an account</button><button type="button" aria-pressed={mode === "up"} onClick={() => setMode("up")}>I am new here</button></div>
      {mode === "up" && <label>Full name<input required minLength={2} autoComplete="name" value={form.full_name} onChange={(e) => set({ full_name: e.target.value })} /></label>}
      <label>Email<input required type="email" autoComplete="username" value={form.email} onChange={(e) => set({ email: e.target.value })} /></label>
      {mode === "up" && <label>Phone, with country code<input required type="tel" autoComplete="tel" placeholder="+92 300 1234567" value={form.phone} onChange={(e) => set({ phone: e.target.value })} /></label>}
      <label>Password<input required type="password" minLength={mode === "up" ? 12 : undefined} autoComplete={mode === "up" ? "new-password" : "current-password"} value={form.password} onChange={(e) => set({ password: e.target.value })} />{mode === "up" && <small>At least 12 characters.</small>}</label>
      {message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
      <button className="wide-button" disabled={busy}>{mode === "in" ? "Sign in" : "Create account"}</button>
      {mode === "in" && <p className="links"><a href="/forgot">Forgot your password?</a>{message?.text.startsWith("Confirm your email") && <button type="button" className="link" onClick={resend}>Send the link again</button>}</p>}
      {mode === "up" && <p className="muted hint">Salons you book with see your name, phone and email.</p>}
    </form>
  );
}

export function AccountPage() {
  const { account, ready } = useCustomer();
  if (!ready) return <Frame title="My account"><p className="muted" role="status">Loading…</p></Frame>;
  if (!account) return <Frame title="Customer sign in" note="See, move and cancel your appointments, and save your favorite salons."><section className="panel"><AuthForm /></section><p className="muted center">Do you work in a salon? <a href="/login/manager">Manager sign in</a> · <a href="/login/staff">Staff sign in</a> · <a href="/signup">Create your salon</a></p></Frame>;
  return <SignedIn />;
}

function SignedIn() {
  const { account, signOut } = useCustomer();
  const { data, error } = useLoad(() => publicApi<PublicAppointment[]>("/my-appointments"), []);
  const [problem, setProblem] = useState("");
  const open = (item: PublicAppointment) => ["booked", "confirmed", "checked_in"].includes(item.status);
  return (
    <Frame title={`Hello, ${account!.full_name}`} note={account!.email}>
      <div className="form-actions between"><a className="button" href="/find">Book an appointment</a><button className="secondary" onClick={() => signOut().catch((failure) => setProblem(errorText(failure)))}>Sign out</button></div>
      <Notice>{error || problem}</Notice>
      {!data ? !error && <p className="muted" role="status">Loading…</p> : <>
        <List title="Coming up" items={data.filter(open).reverse()} empty="Nothing booked" />
        <List title="Earlier" items={data.filter((item) => !open(item))} empty="No earlier visits" />
      </>}
      <section className="panel"><h2>Favorite salons</h2>{account!.favorite_salons.length === 0 ? <p className="muted">Open a salon and choose Save to keep it here.</p> : <ul className="history">{account!.favorite_salons.map((salon) => <li key={salon.slug}><a href={`/salon/${salon.slug}`}>{salon.name}</a></li>)}</ul>}</section>
      <Details />
    </Frame>
  );
}

function List({ title, items, empty }: { title: string; items: PublicAppointment[]; empty: string }) {
  return (
    <section className="panel"><h2>{title}</h2>{items.length === 0 ? <Empty title={empty} /> : <ul className="history lines">{items.map((item) => (
      <li key={item.manage_token}><div><strong>{longDate(item.local_start.slice(0, 10))}, {clock(item.local_start)}</strong> <Status value={item.status} /><small><a href={`/salon/${item.salon_slug}`}>{item.salon_name}</a>, {item.branch_name} · {item.services.join(", ")} with {item.staff_name}</small></div>
        <a className="button secondary" href={`/manage/${item.manage_token}`}>{item.can_change ? "Change" : item.can_review && !item.review_rating ? "Rate" : "Open"}</a>{item.review_rating && <Stars value={item.review_rating} />}</li>))}</ul>}</section>
  );
}

function Details() {
  const { account, reload, signOut } = useCustomer();
  const [person, setPerson] = useState({ full_name: account!.full_name, phone: account!.phone });
  const [change, setChange] = useState({ password: "", new_password: "" });
  const [removing, setRemoving] = useState<string | null>(null);
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const run = (work: () => Promise<unknown>, done: string) => async (event: FormEvent) => {
    event.preventDefault();
    try { await work(); setMessage({ text: done, ok: true }); } catch (failure) { setMessage({ text: errorText(failure), ok: false }); }
  };
  return (
    <section className="panel"><h2>My details</h2>
      {message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
      <form onSubmit={run(async () => { await customerApi("/account", "PUT", person); await reload(); }, "Your details are saved.")}>
        <div className="columns"><label>Full name<input required minLength={2} value={person.full_name} onChange={(e) => setPerson({ ...person, full_name: e.target.value })} /></label>
          <label>Phone, with country code<input required type="tel" value={person.phone} onChange={(e) => setPerson({ ...person, phone: e.target.value })} /></label></div>
        <div><button>Save details</button></div></form>
      <form className="spaced" onSubmit={run(async () => { await customerApi("/account/password", "POST", change); setChange({ password: "", new_password: "" }); }, "Password changed. Other devices are signed out.")}>
        <div className="columns"><label>Current password<input required type="password" autoComplete="current-password" value={change.password} onChange={(e) => setChange({ ...change, password: e.target.value })} /></label>
          <label>New password<input required minLength={12} type="password" autoComplete="new-password" value={change.new_password} onChange={(e) => setChange({ ...change, new_password: e.target.value })} /></label></div>
        <div><button className="secondary">Change password</button></div></form>
      {removing === null ? <button className="link spaced" onClick={() => setRemoving("")}>Delete my account</button> : (
        <form className="confirm spaced" onSubmit={run(async () => { await customerApi("/account/delete", "POST", { password: removing }); await signOut(); }, "")}><p>This deletes your login and favorites. Appointments stay booked, and each salon keeps its own record of your visits. This cannot be undone.</p>
          <label>Your password<input required type="password" value={removing} onChange={(e) => setRemoving(e.target.value)} /></label>
          <div className="form-actions"><button type="button" className="secondary" onClick={() => setRemoving(null)}>Keep my account</button><button className="danger">Delete it</button></div></form>)}
    </section>
  );
}
