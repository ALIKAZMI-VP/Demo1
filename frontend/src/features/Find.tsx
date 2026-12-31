import { FormEvent, useState } from "react";
import { photoUrl, publicApi } from "../api";
import { Found, Place } from "../types";
import { addDays, errorText, money, Notice, Stars, useLoad } from "../ui";
import { SalonMap } from "./Map";
import { Frame } from "./Site";

const MILE = 1.609344;
const localToday = () => { const now = new Date(); return new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10); };
type Spot = { latitude: number; longitude: number; label: string };

export function FindPage() {
  const [form, setForm] = useState({ service: "", name: "", place: "", radius: "5", unit: "km", day: "", from: "", to: "", max_price: "", min_rating: "", open_now: false, sort: "best" });
  const [spot, setSpot] = useState<Spot | null>(null);
  const [places, setPlaces] = useState<Place[]>([]);
  const [asked, setAsked] = useState("");
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState("");
  const set = (change: Partial<typeof form>) => setForm({ ...form, ...change });
  const km = Number(form.radius) * (form.unit === "mi" ? MILE : 1);
  const { data, error } = useLoad(() => publicApi<{ total: number; items: Found[] }>(`/search?${asked}`), [asked]);

  function search(at: Spot | null) {
    const query: Record<string, string> = { sort: form.sort };
    if (form.service.trim()) query.service = form.service.trim();
    if (form.name.trim()) query.name = form.name.trim();
    if (at) Object.assign(query, { latitude: String(at.latitude), longitude: String(at.longitude), radius_km: km.toFixed(3) });
    else if (form.place.trim()) query.city = form.place.trim();
    if (form.day) query.day = form.day;
    if (form.day && form.from) query.from_time = form.from;
    if (form.day && form.to) query.to_time = form.to;
    if (form.max_price) query.max_price = form.max_price;
    if (form.min_rating) query.min_rating = form.min_rating;
    if (form.open_now) query.open_now = "true";
    setAsked(new URLSearchParams(query).toString());
    setSelected("");
  }
  const submit = (event: FormEvent) => { event.preventDefault(); setProblem(""); search(spot); };
  function choose(place: Spot) { setSpot(place); setPlaces([]); search(place); }

  function useMyLocation() {
    if (!navigator.geolocation) { setProblem("Your browser cannot give your location. Type a place instead."); return; }
    setBusy(true);
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => { setBusy(false); setProblem(""); choose({ latitude: coords.latitude, longitude: coords.longitude, label: "your location" }); },
      () => { setBusy(false); setProblem("We could not get your location. Allow it in your browser, or type a place instead."); }, { timeout: 10000 });
  }
  async function lookUp() {
    setBusy(true);
    setProblem("");
    try {
      const found = await publicApi<Place[]>(`/geocode?${new URLSearchParams({ q: form.place })}`);
      setPlaces(found);
      if (!found.length) setProblem("We did not find this place. Try adding the city or country.");
    } catch (failure) { setProblem(errorText(failure)); }
    setBusy(false);
  }
  const bookLink = (item: Found, time = "") => `/book/${item.slug}?${new URLSearchParams({ branch: item.branch_id, ...(form.service.trim() || time ? { service: item.services[0].id } : {}), ...(time ? { day: new URLSearchParams(asked).get("day")!, time } : {}) })}`;
  const far = (item: Found) => (form.unit === "mi" ? `${(item.distance_km! / MILE).toFixed(1)} mi` : `${item.distance_km} km`);

  return (
    <Frame title="Find a salon" note="Search by place, service, day and time, then book." wide>
      <form className="panel" onSubmit={submit}>
        <div className="columns three">
          <label>Service<input placeholder="Haircut, facial, massage…" value={form.service} onChange={(e) => set({ service: e.target.value })} /></label>
          <label>Salon name<input value={form.name} onChange={(e) => set({ name: e.target.value })} /></label>
          <label>City, area or address<input placeholder="Clifton, Karachi" value={form.place} onChange={(e) => { set({ place: e.target.value }); setSpot(null); setPlaces([]); }} /></label>
        </div>
        <div className="row">
          <button type="button" className="secondary" disabled={busy || form.place.trim().length < 3} onClick={lookUp}>Find this place on the map</button>
          <button type="button" className="secondary" disabled={busy} onClick={useMyLocation}>Use my location</button>
          {spot && <span className="near">Within <input type="number" aria-label="Distance" min={0.5} max={300} step={0.5} required value={form.radius} onChange={(e) => set({ radius: e.target.value })} /><select aria-label="Unit" value={form.unit} onChange={(e) => set({ unit: e.target.value })}><option value="km">km</option><option value="mi">miles</option></select> of {spot.label} <button type="button" className="link" onClick={() => { setSpot(null); search(null); }}>Clear</button></span>}
          {spot && ["2", "5", "10"].map((value) => <button key={value} type="button" className="link" onClick={() => set({ radius: value })}>{value}</button>)}
        </div>
        {places.length > 0 && <div className="choices" role="group" aria-label="Places found">{places.map((place, index) => <button type="button" className="secondary left" key={index} onClick={() => choose(place)}>{place.label}</button>)}</div>}
        <div className="columns five">
          <label>Day<input type="date" min={localToday()} max={addDays(localToday(), 365)} value={form.day} onChange={(e) => set({ day: e.target.value })} /></label>
          <label>From<input type="time" disabled={!form.day} value={form.from} onChange={(e) => set({ from: e.target.value })} /></label>
          <label>Until<input type="time" disabled={!form.day} value={form.to} onChange={(e) => set({ to: e.target.value })} /></label>
          <label>Highest price<input type="number" min={0} value={form.max_price} onChange={(e) => set({ max_price: e.target.value })} /></label>
          <label>Rating<select value={form.min_rating} onChange={(e) => set({ min_rating: e.target.value })}><option value="">Any</option>{[3, 4, 4.5].map((stars) => <option key={stars} value={stars}>{stars} stars or more</option>)}</select></label>
        </div>
        <div className="row"><label className="check"><input type="checkbox" checked={form.open_now} onChange={(e) => set({ open_now: e.target.checked })} />Open now</label>
          <label className="near">Sort by <select value={form.sort} onChange={(e) => set({ sort: e.target.value })}><option value="best">Best match</option>{spot && <option value="distance">Distance</option>}<option value="rating">Rating</option><option value="price">Price</option></select></label>
          <button className="push">Search</button></div>
        <Notice>{problem}</Notice>
      </form>
      <Notice>{error}</Notice>
      {!data ? !error && <p className="muted" role="status">Searching…</p> : (
        <div className="found">
          <div>
            <p className="muted" role="status">{data.total === 0 ? "No salon matches. Try a larger distance, another day or fewer filters." : `${data.total} ${data.total === 1 ? "place" : "places"} found${data.total > data.items.length ? `, showing ${data.items.length}` : ""}`}</p>
            {data.items.map((item) => (
              <article key={item.branch_id} className={`panel result${selected === item.branch_id ? " selected" : ""}`} onMouseEnter={() => setSelected(item.branch_id)}>
                {item.logo_id && <img src={photoUrl(item.logo_id)} alt="" width={64} height={64} loading="lazy" />}
                <div><h2><a href={`/salon/${item.slug}`}>{item.salon_name}</a></h2>
                  <p><Stars value={item.rating} count={item.reviews} /> · {item.open_now ? "Open now" : "Closed now"}{item.distance_km !== null && ` · ${far(item)}`}</p>
                  <p className="muted">{[item.branch_name, item.address, item.city].filter(Boolean).join(", ")}</p>
                  <p>{item.services.map((service) => `${service.name} ${money(service.price, item.currency_code)}`).join(" · ")}</p>
                  {item.slots.length > 0 && <div className="row">{item.slots.map((slot) => <a key={slot} className="button secondary" href={bookLink(item, slot)}>{slot}</a>)}<small>{item.services[0].name}</small></div>}
                  <div className="row"><a className="button" href={bookLink(item)}>Book</a>{item.latitude !== null && <a href={`https://www.google.com/maps/dir/?api=1&destination=${item.latitude},${item.longitude}`} target="_blank" rel="noreferrer">Directions</a>}</div></div>
              </article>))}
          </div>
          <div className="map-side"><SalonMap selected={selected} onPick={setSelected} here={spot && { ...spot, km }}
            pins={data.items.filter((item) => item.latitude !== null).map((item) => ({ id: item.branch_id, latitude: item.latitude!, longitude: item.longitude!, label: `${item.salon_name}, ${item.branch_name}` }))} /></div>
        </div>)}
    </Frame>
  );
}
