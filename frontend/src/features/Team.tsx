import { useState } from "react";
import { api } from "../api";
import { Session, Staff, TeamMember } from "../types";
import { Dialog, Notice, PageHead, ROLES, SaveForm, Status, useLoad } from "../ui";

export function Team({ session }: { session: Session }) {
  const staff = useLoad(() => api<Staff[]>("/staff"), []);
  const link = `${window.location.origin}/login/staff?salon=${session.slug}`;
  const [copied, setCopied] = useState(false);
  const { data, error, reload } = useLoad(() => api<TeamMember[]>("/team"), []);
  const [editing, setEditing] = useState<TeamMember | "new" | null>(null);
  const [resetting, setResetting] = useState<TeamMember | null>(null);
  return (
    <>
      <PageHead title="Team logins" note="Who can sign in to this salon, and what they can do."><button disabled={!staff.data} onClick={() => setEditing("new")}>Add login</button></PageHead>
      <Notice>{error || staff.error}</Notice>
      <Notice tone="info">Staff sign in at <a href={link}>{link}</a> <button className="link" onClick={() => navigator.clipboard?.writeText(link).then(() => setCopied(true), () => {})}>{copied ? "Copied" : "Copy"}</button> On a phone, open it and choose Add to home screen.</Notice>
      <section className="panel">
        {!data ? !error && <p className="muted" role="status">Loading…</p> : <div className="table-wrap"><table>
          <thead><tr><th>Name</th><th>Email</th><th>Role</th><th /></tr></thead>
          <tbody>{data.map((item) => <tr key={item.id}><td>{item.full_name} {!item.is_active && <Status value="inactive" />}</td><td>{item.email}</td><td>{ROLES[item.role] ?? item.role}{item.staff_id && <small>Appointments of {staff.data?.find((person) => person.id === item.staff_id)?.full_name}</small>}</td>
            <td className="number">{["manager", "staff", "stylist"].includes(item.role) && <><button className="link" aria-label={`New password for ${item.full_name}`} onClick={() => setResetting(item)}>New password</button> <button className="link" aria-label={`Edit ${item.full_name}`} onClick={() => setEditing(item)}>Edit</button></>}</td></tr>)}</tbody>
        </table></div>}
      </section>
      <section className="panel"><h2>What each role can do</h2>
        <p><strong>Staff:</strong> only their own appointments, messages with their own customers, clocking in and out, and asking for leave.</p>
        <p><strong>Front desk:</strong> all appointments, customers and messages, sales without discounts, and the cash count.</p>
        <p><strong>Manager:</strong> everything the front desk can do, plus services, products, staff, branches, taxes, discounts, refunds and reports.</p>
        <p><strong>Owner:</strong> everything a manager can do, plus these logins.</p>
      </section>
      {editing && staff.data && <MemberForm staff={staff.data} member={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void reload(); }} />}
      {resetting && <PasswordForm member={resetting} onClose={() => setResetting(null)} />}
    </>
  );
}

function MemberForm({ staff, member, onClose, onSaved }: { staff: Staff[]; member: TeamMember | null; onClose: () => void; onSaved: () => void }) {
  const [form, setForm] = useState({ full_name: member?.full_name ?? "", email: member?.email ?? "", role: member?.role ?? "stylist", staff_id: member?.staff_id ?? "" });
  const [active, setActive] = useState(member?.is_active ?? true);
  const [password, setPassword] = useState("");
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title={member ? "Edit login" : "Add login"} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => (member ? api(`/team/${member.id}`, "PUT", { ...form, staff_id: form.staff_id || null, is_active: active }) : api("/team", "POST", { ...form, staff_id: form.staff_id || null, password }))}>
        <label>Full name<input required minLength={2} value={form.full_name} onChange={(e) => set({ full_name: e.target.value })} /></label>
        <label>Email<input required type="email" autoComplete="off" value={form.email} onChange={(e) => set({ email: e.target.value })} /></label>
        <label>Role<select value={form.role} onChange={(e) => set({ role: e.target.value })}><option value="stylist">Staff</option><option value="staff">Front desk</option><option value="manager">Manager</option></select></label>
        <label>Whose appointments are theirs?<select required={form.role === "stylist"} value={form.staff_id} onChange={(e) => { const person = staff.find((item) => item.id === e.target.value); setForm({ ...form, staff_id: e.target.value, full_name: form.full_name || person?.full_name || "", email: form.email || person?.email || "" }); }}><option value="">{form.role === "stylist" ? "Choose…" : "Does not take appointments"}</option>{staff.filter((item) => item.active || item.id === form.staff_id).map((item) => <option key={item.id} value={item.id}>{item.full_name}</option>)}</select><small>People are added on the Staff page first.</small></label>
        {member ? <label className="check"><input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />Can sign in</label>
          : <label>First password<input required minLength={12} maxLength={128} type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /><small>At least 12 characters. They can change it under Settings.</small></label>}
      </SaveForm>
    </Dialog>
  );
}

function PasswordForm({ member, onClose }: { member: TeamMember; onClose: () => void }) {
  const [password, setPassword] = useState("");
  return (
    <Dialog title={`New password for ${member.full_name}`} onClose={onClose}>
      <SaveForm label="Set password" onCancel={onClose} onDone={onClose} onSave={() => api(`/team/${member.id}/password`, "POST", { password })}>
        <label>New password<input required minLength={12} maxLength={128} type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /><small>At least 12 characters. This signs them out everywhere.</small></label>
      </SaveForm>
    </Dialog>
  );
}
