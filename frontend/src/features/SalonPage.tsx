import { useState } from "react";
import { customerApi, photoUrl, publicApi } from "../api";
import { SalonPage } from "../types";
import { DAYS, errorText, money, Notice, Stars, useLoad, WhatsAppLink } from "../ui";
import { SalonMap } from "./Map";
import { Frame, useCustomer } from "./Site";

export function SalonPublicPage({ slug }: { slug: string }) {
  const { account, reload } = useCustomer();
  const { data: salon, error } = useLoad(() => publicApi<SalonPage>(`/salons/${encodeURIComponent(slug)}/page`), [slug]);
  const [problem, setProblem] = useState("");
  if (!salon) return <Frame title="Salon">{error ? <Notice>{error}</Notice> : <p className="muted" role="status">Loading…</p>}</Frame>;
  const saved = account?.favorites.includes(slug);
  async function toggle() {
    if (!account) { window.location.href = "/account"; return; }
    try { await customerApi(`/account/favorites/${encodeURIComponent(slug)}`, saved ? "DELETE" : "PUT"); await reload(); } catch (failure) { setProblem(errorText(failure)); }
  }
  const pins = salon.branches.filter((branch) => branch.latitude !== null).map((branch) => ({ id: branch.id, latitude: branch.latitude!, longitude: branch.longitude!, label: branch.name }));
  return (
    <Frame title={salon.name} wide note={<Stars value={salon.rating} count={salon.review_count} />}>
      <Notice>{problem}</Notice>
      <div className="row head-row">{salon.logo_id && <img className="logo" src={photoUrl(salon.logo_id)} alt={`Logo of ${salon.name}`} />}<a className="button" href={`/book/${slug}`}>Book an appointment</a><button className="secondary" aria-pressed={Boolean(saved)} onClick={toggle}>{saved ? "Saved" : "Save"}</button>{salon.website && <a href={salon.website} target="_blank" rel="noreferrer nofollow">Website</a>}</div>
      {salon.about && <section className="panel"><p className="keep-lines">{salon.about}</p></section>}
      {salon.gallery.length > 0 && <div className="gallery">{salon.gallery.map((id, index) => <a key={id} href={photoUrl(id)} target="_blank" rel="noreferrer"><img src={photoUrl(id)} alt={`${salon.name}, picture ${index + 1}`} loading="lazy" /></a>)}</div>}
      <section className="panel"><h2>Services</h2><div className="table-wrap"><table><tbody>{salon.services.map((service) => <tr key={service.id}><td>{service.name}<small>{service.duration_minutes} min</small></td><td className="number">{salon.branches.length > 1 && "from "}{money(service.price, salon.currency_code)}</td></tr>)}</tbody></table></div></section>
      {pins.length > 0 && <SalonMap pins={pins} />}
      <div className="cards">{salon.branches.map((branch) => (
        <section className="panel" key={branch.id}><h2>{branch.name}</h2>
          <p><Stars value={branch.rating} count={branch.reviews} /> · {branch.open_now ? "Open now" : "Closed now"}</p>
          <p className="muted">{[branch.address, branch.city].filter(Boolean).join(", ")}{branch.phone && <><br /><a href={`tel:${branch.phone}`}>{branch.phone}</a></>}</p>
          {branch.whatsapp && <p><WhatsAppLink button phone={branch.whatsapp} text={`Hello ${salon.name}, I have a question.`}>Ask on WhatsApp</WhatsAppLink></p>}
          <dl className="hours">{DAYS.map((name, weekday) => { const day = branch.hours.find((item) => item.weekday === weekday); return <div key={name}><dt>{name}</dt><dd>{day ? `${day.opens} – ${day.closes}` : "Closed"}</dd></div>; })}</dl>
          {branch.special_days.length > 0 && <><strong>Different on</strong>{branch.special_days.map((day) => <small key={day}>{day}</small>)}</>}
          {branch.latitude !== null && <p><a href={`https://www.google.com/maps/dir/?api=1&destination=${branch.latitude},${branch.longitude}`} target="_blank" rel="noreferrer">Directions</a></p>}
        </section>))}</div>
      <section className="panel"><h2>Reviews</h2>{salon.reviews.length === 0 ? <p className="muted">No reviews yet. Only customers who completed a visit can write one.</p> : <ul className="history">{salon.reviews.map((review, index) => (
        <li key={index}><Stars value={review.rating} /> <strong>{review.author}</strong><small>{review.branch_name} · {review.day}</small>{review.comment && <p className="keep-lines">{review.comment}</p>}{review.reply && <p className="note"><strong>Answer from the salon:</strong> {review.reply}</p>}</li>))}</ul>}</section>
    </Frame>
  );
}
