import { FormEvent, useEffect, useState } from "react";
import { adminLogin, customerApi, login } from "../api";
import { APP } from "../brand";
import { errorText, Notice } from "../ui";

const SLUG_KEY = "salonsphere.slug";
const DOOR_KEY = "salonsphere.door";
const saved = (key: string) => { try { return localStorage.getItem(key) ?? ""; } catch { return ""; } };
/** How this person signed in last time, on this device. */
export const lastDoor = () => saved(DOOR_KEY);
const keep = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* only a convenience */ } };

type Door = "manager" | "staff" | "admin";
const DOORS: Record<Door, { title: string; note: string }> = {
  manager: { title: "Salon manager", note: "For owners, managers and the front desk." },
  staff: { title: "Staff", note: "For stylists, beauticians and therapists. See your day and your messages." },
  admin: { title: "Super admin", note: "For the person who runs the whole system and all salons." },
};

/** Manager, staff, customer, and the super admin. */
export function LoginChooser() {
  useEffect(() => { document.title = `Sign in · ${APP}`; }, []);
  return (
    <main className="page"><section className="card doors">
      <h1>{APP}</h1><p className="subtitle">Who is signing in?</p>
      <a href="/login/manager"><strong>Salon manager</strong><span>Calendar, sales, staff, reports and settings</span></a>
      <a href="/login/staff"><strong>Staff</strong><span>My appointments, messages, attendance and leave</span></a>
      <a href="/login/customer"><strong>Customer</strong><span>Book, move or cancel my appointments</span></a>
      <p className="links"><a href="/">About {APP}</a><a href="/login/admin">Super admin</a></p>
    </section></main>
  );
}

export function Login({ onSignedIn, problem }: { onSignedIn: () => Promise<void>; problem: string }) {
  const asked = window.location.pathname.split("/")[2] || (window.location.search === "?app" ? lastDoor() : "");
  if (asked !== "manager" && asked !== "staff" && asked !== "admin") return <>{problem && <div className="top-notice"><Notice>{problem}</Notice></div>}<LoginChooser /></>;
  return <SalonLogin door={asked} onSignedIn={onSignedIn} problem={problem} />;
}

function SalonLogin({ door, onSignedIn, problem }: { door: Door; onSignedIn: () => Promise<void>; problem: string }) {
  const [slug, setSlug] = useState(() => new URLSearchParams(window.location.search).get("salon") ?? saved(SLUG_KEY));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { title, note } = DOORS[door];
  useEffect(() => { document.title = `${title} sign in · ${APP}`; }, [title]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      if (door === "admin") await adminLogin(email, password);
      else { await login(slug.trim().toLowerCase(), email, password); keep(SLUG_KEY, slug.trim().toLowerCase()); }
      keep(DOOR_KEY, door);
      await onSignedIn();
      window.history.replaceState(null, "", "/");
    } catch (failure) {
      setError(errorText(failure));
      setBusy(false);
    }
  }

  return (
    <main className="page">
      <section className={`card door-${door}`}>
        <p className="door-brand">{APP}</p>
        <h1>{title} sign in</h1>
        <p className="subtitle">{note}</p>
        <form onSubmit={submit}>
          {door !== "admin" && <label>Salon code<input required autoCapitalize="none" autoCorrect="off" value={slug} onChange={(event) => setSlug(event.target.value)} /><small>{door === "staff" ? "Your salon owner gives you this code." : "The short name you chose for your salon, for example rose."}</small></label>}
          <label>Email<input required type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} /></label>
          <label>Password<input required type={show ? "text" : "password"} autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></label>
          <label className="check"><input type="checkbox" checked={show} onChange={(event) => setShow(event.target.checked)} />Show password</label>
          <button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
        <Notice>{error || problem}</Notice>
        {error.startsWith("Confirm your email") && <button className="link" onClick={() => customerApi("/auth/resend", "POST", { tenant_slug: slug.trim(), email }).then(() => setError("If this address still needs confirming, a new link is on its way."), (failure) => setError(errorText(failure)))}>Send the link again</button>}
        <p className="links">{door === "admin" ? <span className="muted">Forgot it? Run make-admin again.</span> : <a href="/forgot?salon">Forgot your password?</a>}<a href="/login">Other ways to sign in</a></p>
      </section>
    </main>
  );
}
