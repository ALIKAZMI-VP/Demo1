import { createPortal } from "react-dom";
import { FormEvent, ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { DayHours, Service, Session, TaxRate } from "./types";

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : "Something went wrong";
}

export function money(value: string | number, currency: string) {
  // Whole amounts stay short; anything else shows its decimals instead of being rounded.
  const amount = Number(value);
  const digits = Number.isInteger(amount) ? 0 : 2;
  return new Intl.NumberFormat("en", { style: "currency", currency, currencyDisplay: "code", minimumFractionDigits: digits, maximumFractionDigits: 3 }).format(amount);
}

/** Today's date (YYYY-MM-DD) in the given time zone. */
export function todayIn(timeZone: string) {
  return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
}
export function addDays(day: string, count: number) {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + count);
  return date.toISOString().slice(0, 10);
}
export function longDate(day: string) {
  return new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${day}T00:00:00Z`));
}
export const clock = (local: string) => local.slice(11, 16);
export const can = (session: Session, permission: string) => session.permissions.includes(permission);

/** Load data, reload on demand, and ignore replies that arrive after newer ones. */
export function useLoad<T>(load: () => Promise<T>, keys: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const latest = useRef(0);
  const reload = useCallback(async () => {
    const mine = ++latest.current;
    try {
      const result = await load();
      if (mine === latest.current) { setData(result); setError(""); }
    } catch (problem) {
      if (mine === latest.current) setError(errorText(problem));
    }
  }, keys);
  useEffect(() => { void reload(); return () => { latest.current++; }; }, [reload]);
  return { data, error, reload };
}

/** Run again every so many seconds while the page is visible. */
export function useEvery(seconds: number, work: () => unknown) {
  const latest = useRef(work);
  latest.current = work;
  useEffect(() => {
    const tick = () => { if (!document.hidden) latest.current(); };
    const timer = setInterval(tick, seconds * 1000);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", tick); };
  }, [seconds]);
}

/** Opens WhatsApp on this phone or computer with the text already written. Free, and needs no connection to Meta. */
export function WhatsAppLink({ phone, text, button = false, children = "WhatsApp" }: { phone: string; text: string; button?: boolean; children?: ReactNode }) {
  return <a className={button ? "button whatsapp" : undefined} target="_blank" rel="noreferrer" href={`https://wa.me/${phone.replace(/\D/g, "")}${text ? `?text=${encodeURIComponent(text)}` : ""}`}>{children}</a>;
}

export function Notice({ children, tone = "error" }: { children: ReactNode; tone?: "error" | "info" }) {
  return children ? <p className={`notice ${tone}`} role={tone === "error" ? "alert" : "status"}>{children}</p> : null;
}

export function Status({ value }: { value: string }) {
  return <span className={`status ${value}`}>{statusLabel(value)}</span>;
}
export function statusLabel(value: string) {
  return ({ booked: "Booked", confirmed: "Confirmed", checked_in: "Checked in", completed: "Completed", cancelled: "Cancelled", no_show: "No-show", inactive: "Inactive", paid: "Paid", part_paid: "Part paid", unpaid: "Unpaid", refunded: "Refunded", part_refunded: "Part refunded", void: "Void", active: "Active", upcoming: "Starts later", ended: "Ended", suspended: "Suspended", new: "New", done: "Answered", requested: "Waiting for approval", approved: "Approved", declined: "Declined" } as Record<string, string>)[value] ?? value;
}

export const METHODS: Record<string, string> = { cash: "Cash", card: "Card", bank_transfer: "Bank transfer", wallet: "Mobile wallet", other: "Other" };
export const ROLES: Record<string, string> = { tenant_owner: "Owner", manager: "Manager", staff: "Front desk", stylist: "Staff" };
export const moneyStep = (session: Session) => 1 / 10 ** session.currency_decimals;

/** Price and availability at one branch, which can differ from the usual ones. */
export const priceAt = (service: Service, branchId: string) => service.branch_terms.find((terms) => terms.branch_id === branchId)?.price ?? service.price;
export const offeredAt = (service: Service, branchId: string) => service.active && (service.branch_terms.find((terms) => terms.branch_id === branchId)?.offered ?? true);

export function Stars({ value, count }: { value: number | null; count?: number }) {
  if (value === null) return <span className="muted stars-text">No ratings yet</span>;
  return <span className="stars-text" title={`${value} of 5`}><span aria-hidden="true"><b>★</b> {value.toFixed(1)}{count !== undefined && ` (${count})`}</span><span className="hidden">{value} of 5 stars{count !== undefined && `, ${count} ratings`}</span></span>;
}

export function StarInput({ value, onChange, label }: { value: number; onChange: (stars: number) => void; label: string }) {
  return <fieldset className="stars"><legend>{label}</legend><div>{[1, 2, 3, 4, 5].map((stars) => (
    <label key={stars} className={stars <= value ? "on" : ""}><input type="radio" name={label} checked={value === stars} onChange={() => onChange(stars)} /><span aria-hidden="true">★</span><span className="hidden">{stars} {stars === 1 ? "star" : "stars"}</span></label>))}</div></fieldset>;
}

/** What a plan gives, for example "5 × Haircut, 10% off services". */
export function planTerms(services: { name: string; quantity: number }[], serviceDiscount: string, productDiscount: string) {
  return [...services.map((item) => `${item.quantity} × ${item.name}`),
    ...(Number(serviceDiscount) ? [`${Number(serviceDiscount)}% off services`] : []), ...(Number(productDiscount) ? [`${Number(productDiscount)}% off products`] : [])].join(", ");
}

export function TaxSelect({ value, rates, onChange }: { value: string; rates: TaxRate[]; onChange: (id: string) => void }) {
  return <label>Tax<select value={value} onChange={(event) => onChange(event.target.value)}><option value="">No tax</option>
    {rates.filter((rate) => rate.active || rate.id === value).map((rate) => <option key={rate.id} value={rate.id}>{rate.name} {Number(rate.percent)}%{rate.inclusive ? " (in price)" : ""}</option>)}</select></label>;
}

export function PageHead({ title, note, children }: { title: string; note?: ReactNode; children?: ReactNode }) {
  return (
    <header className="page-head">
      <div><h1>{title}</h1>{note && <p className="muted">{note}</p>}</div>
      <div className="actions">{children}</div>
    </header>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="empty"><strong>{title}</strong>{children && <p>{children}</p>}</div>;
}

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { if (!ref.current?.open) ref.current?.showModal(); }, []);
  // Rendered outside the page, so a dialog opened from a form is not nested in that form.
  return createPortal(
    <dialog ref={ref} aria-label={title} onCancel={(event) => { event.preventDefault(); onClose(); }}>
      <div className="dialog-head"><h2>{title}</h2><button type="button" className="icon" aria-label="Close" onClick={onClose}>×</button></div>
      {children}
    </dialog>, document.body);
}

/** A form that shows errors, blocks double clicks and closes itself after saving. */
export function SaveForm({ onSave, onDone, onCancel, children, label = "Save", disabled = false }: {
  onSave: () => Promise<unknown>; onDone: () => void; onCancel: () => void; children: ReactNode; label?: string; disabled?: boolean;
}) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    event.stopPropagation();
    setBusy(true);
    setError("");
    try { await onSave(); onDone(); } catch (problem) { setError(errorText(problem)); setBusy(false); }
  }
  return (
    <form onSubmit={submit}>
      {children}
      <Notice>{error}</Notice>
      <div className="form-actions">
        <button type="button" className="secondary" onClick={onCancel}>Cancel</button>
        <button type="submit" disabled={busy || disabled}>{busy ? "Saving…" : label}</button>
      </div>
    </form>
  );
}

export function HoursEditor({ value, onChange, legend }: { value: DayHours[]; onChange: (hours: DayHours[]) => void; legend: string }) {
  const update = (weekday: number, change: Partial<DayHours>) => onChange(value.map((day) => (day.weekday === weekday ? { ...day, ...change } : day)));
  return (
    <fieldset>
      <legend>{legend}</legend>
      {DAYS.map((name, weekday) => {
        const day = value.find((item) => item.weekday === weekday);
        return (
          <div className="hours-row" key={name}>
            <label className="check">
              <input type="checkbox" checked={Boolean(day)} onChange={(event) => onChange(event.target.checked
                ? [...value, { weekday, opens: value[0]?.opens ?? "09:00", closes: value[0]?.closes ?? "17:00" }]
                : value.filter((item) => item.weekday !== weekday))} />{name}
            </label>
            {day ? <>
              <input type="time" required aria-label={`${name} from`} value={day.opens} onChange={(event) => update(weekday, { opens: event.target.value })} />
              <input type="time" required aria-label={`${name} until`} value={day.closes} onChange={(event) => update(weekday, { closes: event.target.value })} />
            </> : <span className="muted">Closed</span>}
          </div>
        );
      })}
    </fieldset>
  );
}
