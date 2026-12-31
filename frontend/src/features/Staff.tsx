import { useState } from "react";
import { api } from "../api";
import { Branch, Service, Session, Staff } from "../types";
import { can, DAYS, Dialog, Empty, HoursEditor, Notice, PageHead, SaveForm, Status, useLoad, WhatsAppLink } from "../ui";

export function StaffPage({ session, branches }: { session: Session; branches: Branch[] }) {
  const { data, error, reload } = useLoad(async () => {
    const [staff, services] = await Promise.all([api<Staff[]>("/staff"), api<Service[]>("/services")]);
    return { staff, services };
  }, []);
  const [editing, setEditing] = useState<Staff | "new" | null>(null);
  const manage = can(session, "catalog.manage");
  const active = branches.filter((branch) => branch.active);
  return (
    <>
      <PageHead title="Staff" note="Who works where, what they do and when.">
        {manage && <button disabled={!data || !active.length} onClick={() => setEditing("new")}>Add staff member</button>}
      </PageHead>
      <Notice>{error}</Notice>
      {!active.length && <Notice tone="info">Add or activate a branch before adding staff.</Notice>}
      <section className="panel">
        {!data ? !error && <p className="muted" role="status">Loading…</p> : data.staff.length === 0 ? <Empty title="No staff yet">Add your services first, then choose what each person offers.</Empty> : (
          <div className="table-wrap"><table>
            <thead><tr><th>Name</th><th>Branch</th><th>Services</th><th>Works</th><th /></tr></thead>
            <tbody>{data.staff.map((item) => (
              <tr key={item.id}>
                <td>{item.full_name} {!item.active && <Status value="inactive" />}<small>{item.job_title}</small>{item.phone && <small><WhatsAppLink phone={item.phone} text={`Hello ${item.full_name}, `} /></small>}</td>
                <td>{branches.find((branch) => branch.id === item.branch_id)?.name}</td>
                <td>{data.services.filter((service) => item.service_ids.includes(service.id)).map((service) => service.name).join(", ") || "None"}</td>
                <td>{item.hours.length === 7 ? "Every day" : item.hours.map((day) => DAYS[day.weekday].slice(0, 3)).join(", ") || "No hours set"}</td>
                <td className="number">{manage && <button className="link" aria-label={`Edit ${item.full_name}`} onClick={() => setEditing(item)}>Edit</button>}</td>
              </tr>))}
            </tbody>
          </table></div>
        )}
      </section>
      {editing && data && <StaffForm member={editing === "new" ? null : editing} branches={branches} services={data.services}
        onClose={() => setEditing(null)} onSaved={() => { setEditing(null); void reload(); }} />}
    </>
  );
}

function StaffForm({ member, branches, services, onClose, onSaved }: { member: Staff | null; branches: Branch[]; services: Service[]; onClose: () => void; onSaved: () => void }) {
  const choices = branches.filter((branch) => branch.active || branch.id === member?.branch_id);
  const [form, setForm] = useState({
    full_name: member?.full_name ?? "", job_title: member?.job_title ?? "", phone: member?.phone ?? "", email: member?.email ?? "",
    branch_id: member?.branch_id ?? choices[0].id, active: member?.active ?? true, whatsapp_alerts: member?.whatsapp_alerts ?? false, service_commission: String(Number(member?.service_commission ?? 0)), product_commission: String(Number(member?.product_commission ?? 0)), hours: member?.hours ?? choices[0].hours,
    service_ids: member?.service_ids ?? services.filter((service) => service.active).map((service) => service.id),
  });
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  return (
    <Dialog title={member ? "Edit staff member" : "Add staff member"} onClose={onClose}>
      <SaveForm onCancel={onClose} onDone={onSaved} onSave={() => api(member ? `/staff/${member.id}` : "/staff", member ? "PUT" : "POST", form)}>
        <div className="columns">
          <label>Full name<input required minLength={2} value={form.full_name} onChange={(e) => set({ full_name: e.target.value })} /></label>
          <label>Job title<input placeholder="Stylist" value={form.job_title} onChange={(e) => set({ job_title: e.target.value })} /></label>
          <label>Phone<input type="tel" value={form.phone} onChange={(e) => set({ phone: e.target.value })} /></label>
          <label>Email<input type="email" value={form.email} onChange={(e) => set({ email: e.target.value })} /></label>
        </div>
        <label>Branch<select value={form.branch_id} onChange={(e) => set({ branch_id: e.target.value })}>{choices.map((branch) => <option key={branch.id} value={branch.id}>{branch.name}</option>)}</select></label>
        <fieldset>
          <legend>Services this person offers</legend>
          {services.length === 0 && <p className="muted">No services yet. Add them on the Services page, then edit this person.</p>}
          <div className="checks">{services.filter((service) => service.active || form.service_ids.includes(service.id)).map((service) => (
            <label className="check" key={service.id}><input type="checkbox" checked={form.service_ids.includes(service.id)} onChange={(e) => set({
              service_ids: e.target.checked ? [...form.service_ids, service.id] : form.service_ids.filter((id) => id !== service.id),
            })} />{service.name}</label>))}
          </div>
        </fieldset>
        <div className="columns"><label>Commission on services (%)<input required type="number" min={0} max={100} step={0.5} value={form.service_commission} onChange={(e) => set({ service_commission: e.target.value })} /></label>
          <label>Commission on products (%)<input required type="number" min={0} max={100} step={0.5} value={form.product_commission} onChange={(e) => set({ product_commission: e.target.value })} /></label></div>
        <HoursEditor legend="Working hours" value={form.hours} onChange={(hours) => set({ hours })} />
        <label className="check"><input type="checkbox" checked={form.whatsapp_alerts} onChange={(e) => set({ whatsapp_alerts: e.target.checked })} />Agreed to get WhatsApp alerts about their appointments</label>
        {form.whatsapp_alerts && !form.phone && <Notice tone="info">Add their phone number above.</Notice>}
        <label className="check"><input type="checkbox" checked={form.active} onChange={(e) => set({ active: e.target.checked })} />Currently working here</label>
      </SaveForm>
    </Dialog>
  );
}
