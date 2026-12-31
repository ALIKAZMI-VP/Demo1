import { ChangeEvent, FormEvent, useState } from "react";
import { api, photoUrl } from "../api";
import { Profile, Session } from "../types";
import { errorText, Notice, PageHead, useLoad } from "../ui";

export function ProfilePage({ session }: { session: Session }) {
  const { data, error } = useLoad(() => api<Profile>("/profile"), []);
  return <><PageHead title="Salon page" note="What customers see when they open your salon."><a className="button secondary" href={`/salon/${session.slug}`} target="_blank" rel="noreferrer">View page</a></PageHead>
    <p className="muted">The page is public when online booking is switched on under <a href="#settings">Settings</a>.</p>
    {data ? <Editor saved={data} /> : error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>}</>;
}

function Editor({ saved }: { saved: Profile }) {
  const [profile, setProfile] = useState(saved);
  const [form, setForm] = useState({ name: saved.name, about: saved.about ?? "", website: saved.website ?? "" });
  const [message, setMessage] = useState<{ text: string; ok: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  async function run(work: () => Promise<Profile>, done: string) {
    setBusy(true);
    try { setProfile(await work()); setMessage({ text: done, ok: true }); } catch (failure) { setMessage({ text: errorText(failure), ok: false }); }
    setBusy(false);
  }
  function upload(kind: string) {
    return (event: ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      event.target.value = "";
      if (!file) return;
      if (file.size > 8 * 1024 * 1024) { setMessage({ text: "The picture can be at most 8 MB.", ok: false }); return; }
      const body = new FormData();
      body.append("kind", kind);
      body.append("file", file);
      void run(() => api<Profile>("/profile/photos", "POST", body), "Picture added.");
    };
  }
  const picture = (id: string, name: string) => <figure key={id}><img src={photoUrl(id)} alt={name} /><button className="link" disabled={busy} aria-label={`Remove ${name}`} onClick={() => run(() => api<Profile>(`/profile/photos/${id}`, "DELETE"), "Picture removed.")}>Remove</button></figure>;
  const logo = profile.photos.find((photo) => photo.kind === "logo"), gallery = profile.photos.filter((photo) => photo.kind === "gallery");
  return (
    <>
      {message && <Notice tone={message.ok ? "info" : "error"}>{message.text}</Notice>}
      <section className="panel"><form onSubmit={(event: FormEvent) => { event.preventDefault(); void run(() => api<Profile>("/profile", "PUT", form), "Saved."); }}>
        <div className="columns"><label>Salon name<input required minLength={2} maxLength={200} value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label>Website<input maxLength={300} placeholder="www.example.com" value={form.website} onChange={(e) => setForm({ ...form, website: e.target.value })} /></label></div>
        <label>About your salon<textarea rows={5} maxLength={2000} value={form.about} onChange={(e) => setForm({ ...form, about: e.target.value })} /></label>
        <div className="form-actions"><button disabled={busy}>Save</button></div></form></section>
      <section className="panel"><h2>Logo</h2><div className="pictures">{logo && picture(logo.id, "the logo")}</div>
        <label>{logo ? "Replace the logo" : "Add a logo"}<input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={upload("logo")} /></label></section>
      <section className="panel"><h2>Pictures ({gallery.length} of 12)</h2><div className="pictures">{gallery.map((photo, index) => picture(photo.id, `picture ${index + 1}`))}</div>
        {gallery.length < 12 && <label>Add a picture<input type="file" accept="image/jpeg,image/png,image/webp" disabled={busy} onChange={upload("gallery")} /></label>}
        <p className="muted hint">JPG, PNG or WebP, up to 8 MB. Ask people for permission before showing them.</p></section>
    </>
  );
}
