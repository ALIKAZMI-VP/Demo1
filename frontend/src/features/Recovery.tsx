import { FormEvent, ReactNode, useEffect, useState } from "react";
import { customerApi, publicApi } from "../api";
import { Regions } from "../types";
import { errorText, Notice, useLoad } from "../ui";
import { Frame } from "./Site";

const SLUG_KEY = "salonsphere.slug";
const homeOf = (kind: string) => (kind === "salon" ? "/" : "/account");
/** The secret from the email link. Removed from the address bar, so it is not left in the history. */
function takeToken() {
  if (!/^\/(verify|reset)\/?$/.test(window.location.pathname)) return ""; // elsewhere "#" is the open page
  const token = window.location.hash.slice(1);
  if (token) window.history.replaceState(null, "", window.location.pathname);
  return token;
}
const firstToken = takeToken();

function useSubmit(work: () => Promise<void>) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try { await work(); } catch (failure) { setError(errorText(failure)); }
    setBusy(false);
  };
  return { submit, error, busy };
}
const Panel = ({ children }: { children: ReactNode }) => <section className="panel">{children}</section>;

export function ForgotPage() {
  const [salon, setSalon] = useState(new URLSearchParams(window.location.search).has("salon"));
  const [slug, setSlug] = useState(() => { try { return localStorage.getItem(SLUG_KEY) ?? ""; } catch { return ""; } });
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const { submit, error, busy } = useSubmit(async () => {
    await (salon ? customerApi("/auth/forgot", "POST", { tenant_slug: slug, email }) : customerApi("/account/forgot", "POST", { email }));
    setSent(true);
  });
  return (
    <Frame title="Forgot your password?"><Panel>{sent ? <p>If this login exists, we sent a link to {email}. It works for one hour. Check your spam folder too.</p> : (
      <form onSubmit={submit}>
        <div className="tabs" role="group" aria-label="Kind of login"><button type="button" aria-pressed={!salon} onClick={() => setSalon(false)}>I am a customer</button><button type="button" aria-pressed={salon} onClick={() => setSalon(true)}>I work at a salon</button></div>
        {salon && <label>Salon code<input required value={slug} onChange={(e) => setSlug(e.target.value)} /></label>}
        <label>Email<input required type="email" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
        <Notice>{error}</Notice><button className="wide-button" disabled={busy}>Send me a link</button>
      </form>)}</Panel></Frame>
  );
}

export function ResetPage() {
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [kind, setKind] = useState("");
  const { submit, error, busy } = useSubmit(async () => {
    if (password !== again) throw new Error("The passwords do not match.");
    setKind((await customerApi<{ kind: string }>("/links/reset", "POST", { token: firstToken, password })).kind);
  });
  return (
    <Frame title="Choose a new password"><Panel>{kind ? <p>Your password is changed. <a href={homeOf(kind)}>Sign in</a></p> : !firstToken ? <p>Open the link in your email again, or <a href="/forgot">ask for a new one</a>.</p> : (
      <form onSubmit={submit}>
        <label>New password<input required minLength={12} maxLength={128} type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /><small>At least 12 characters.</small></label>
        <label>Repeat it<input required type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} /></label>
        <Notice>{error}</Notice><button className="wide-button" disabled={busy}>Save password</button>
        <p className="links"><a href="/forgot">Ask for a new link</a></p>
      </form>)}</Panel></Frame>
  );
}

let verifying: Promise<{ kind: string }> | null = null; // the link works once, so only ask once

export function VerifyPage() {
  const [kind, setKind] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    if (!firstToken) { setError("Open the link in your email again."); return; }
    verifying ??= customerApi<{ kind: string }>("/links/verify", "POST", { token: firstToken });
    verifying.then((reply) => setKind(reply.kind), (failure) => setError(errorText(failure)));
  }, []);
  return <Frame title="Confirm your email"><Panel>{kind ? <p>Your email address is confirmed. <a href={homeOf(kind)}>Sign in</a></p> : error ? <Notice>{error}</Notice> : <p role="status">Confirming…</p>}</Panel></Frame>;
}

export function OwnerSignupPage() {
  const regions = useLoad(() => publicApi<Regions>("/regions"), []);
  const [form, setForm] = useState({ name: "", slug: "", country_code: "PK", currency_code: "PKR", timezone_id: "Asia/Karachi", owner_name: "", owner_email: "", owner_password: "" });
  const [ownSlug, setOwnSlug] = useState(false);
  const [done, setDone] = useState<"" | "ready" | "check">("");
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const slugOf = (name: string) => name.toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
  const { submit, error, busy } = useSubmit(async () => {
    const reply = await customerApi<{ check_email: boolean }>("/tenants", "POST", form);
    try { localStorage.setItem(SLUG_KEY, form.slug); } catch { /* only a convenience */ }
    setDone(reply.check_email ? "check" : "ready");
  });
  if (!regions.data) return <Frame title="Create your salon">{regions.error ? <Notice>{regions.error}</Notice> : <p className="muted" role="status">Loading…</p>}</Frame>;
  if (!regions.data.can_register) return <Frame title="Create your salon"><Panel><p>New salons cannot sign up here at the moment. Please contact the person who runs this site.</p></Panel></Frame>;
  if (done) return <Frame title="Your salon is created"><Panel><p>{done === "check" ? `We sent a link to ${form.owner_email}. Open it to confirm your address, then sign in.` : "You can sign in now."}</p><p>Your salon code is <strong>{form.slug}</strong>. You need it to sign in.</p><a className="button" href="/">Go to sign in</a></Panel></Frame>;
  return (
    <Frame title="Create your salon" note="You can add branches, services and staff after signing in."><Panel><form onSubmit={submit}>
      <label>Salon name<input required minLength={2} maxLength={200} value={form.name} onChange={(e) => set({ name: e.target.value, ...(ownSlug ? {} : { slug: slugOf(e.target.value) }) })} /></label>
      <label>Salon code<input required minLength={2} maxLength={100} pattern="[a-z0-9\-]+" value={form.slug} onChange={(e) => { setOwnSlug(true); set({ slug: e.target.value.toLowerCase() }); }} /><small>Small letters, digits and dashes. It is part of your web address: /salon/{form.slug || "your-salon"}</small></label>
      <div className="columns three">
        <label>Country<select value={form.country_code} onChange={(e) => { const country = regions.data!.countries.find((item) => item.code === e.target.value)!; set({ country_code: country.code, currency_code: country.currency, timezone_id: country.timezone }); }}>{regions.data.countries.map((item) => <option key={item.code} value={item.code}>{item.name}</option>)}</select></label>
        <label>Currency<select value={form.currency_code} onChange={(e) => set({ currency_code: e.target.value })}>{regions.data.currencies.map((item) => <option key={item.code} value={item.code}>{item.code} · {item.name}</option>)}</select></label>
        <label>Time zone<select value={form.timezone_id} onChange={(e) => set({ timezone_id: e.target.value })}>{[...new Set([form.timezone_id, ...regions.data.countries.map((item) => item.timezone)])].sort().map((zone) => <option key={zone}>{zone}</option>)}</select></label>
      </div>
      <label>Your name<input required minLength={2} autoComplete="name" value={form.owner_name} onChange={(e) => set({ owner_name: e.target.value })} /></label>
      <label>Your email<input required type="email" autoComplete="username" value={form.owner_email} onChange={(e) => set({ owner_email: e.target.value })} /></label>
      <label>Password<input required minLength={12} maxLength={128} type="password" autoComplete="new-password" value={form.owner_password} onChange={(e) => set({ owner_password: e.target.value })} /><small>At least 12 characters.</small></label>
      <p className="muted hint">The currency and country cannot be changed later.</p>
      <Notice>{error}</Notice><button className="wide-button" disabled={busy}>Create salon</button>
    </form></Panel></Frame>
  );
}
