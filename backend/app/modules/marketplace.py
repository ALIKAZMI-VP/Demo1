"""Public salon search, salon pages, address search and the list of countries."""
import threading
import time as clock
from collections import OrderedDict
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from math import asin, cos, radians, sin, sqrt
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Branch, Country, Currency, Photo, Review, Service, Staff, Tenant, TenantSettings
from app.modules import booking
from app.modules.branches import branch_zone
from app.modules.common import DayHours, Money, Output, to_local
from app.modules.limits import Limit
from app.modules.messages import salon_settings
from app.modules.online import _able_staff, _free, looking
from app.modules.profile import photos_of
from app.modules.reviews import averages, overall
from app.modules.services import offered_at, price_at
from app.seed import REGIONS

router = APIRouter(prefix="/public", tags=["salon search"])
geocode_limit = Limit(20, 60)
MAX_CHECKED = 60  # branches whose calendars are read in one search
MAX_RESULTS = 30


class FoundService(Output):
    id: UUID
    name: str
    price: Money
    duration_minutes: int


class Found(Output):
    slug: str
    salon_name: str
    branch_id: UUID
    branch_name: str
    address: str | None
    city: str | None
    country_code: str
    latitude: float | None
    longitude: float | None
    distance_km: float | None
    logo_id: UUID | None
    rating: float | None
    reviews: int
    open_now: bool
    currency_code: str
    services: list[FoundService]
    slots: list[str]


class SearchResult(Output):
    total: int
    items: list[Found]


class PublicReview(Output):
    author: str
    rating: int
    comment: str | None
    reply: str | None
    branch_name: str
    day: str


class PageBranch(Output):
    id: UUID
    name: str
    phone: str | None
    whatsapp: str | None
    address: str | None
    city: str | None
    latitude: float | None
    longitude: float | None
    timezone_id: str
    hours: list[DayHours]
    special_days: list[str]
    open_now: bool
    rating: float | None
    reviews: int


class SalonPage(Output):
    slug: str
    name: str
    about: str | None
    website: str | None
    currency_code: str
    logo_id: UUID | None
    gallery: list[UUID]
    rating: float | None
    review_count: int
    branches: list[PageBranch]
    services: list[FoundService]
    reviews: list[PublicReview]


class Place(Output):
    label: str
    latitude: float
    longitude: float


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    a = sin(radians(lat2 - lat1) / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lng2 - lng1) / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))


def is_open(branch: Branch) -> bool:
    now = datetime.now(branch_zone(branch))
    hours = booking.branch_hours(branch, now.date())
    return bool(hours and hours.opens <= now.time() < hours.closes)


def _like(column, text: str):
    return column.icontains(text, autoescape=True)


@router.get("/regions")
def regions(db: Session = Depends(get_db)):
    """Countries with their usual currency and time zone, for the sign-up forms."""
    active = {code for (code,) in db.query(Country.code).filter(Country.active.is_(True))}
    return {"countries": [c for c in REGIONS["countries"] if c["code"] in active],
            "currencies": [{"code": c.code, "name": c.name} for c in
                           db.query(Currency).filter(Currency.active.is_(True)).order_by(Currency.code)],
            "can_register": settings.allow_registration, "email_ready": bool(settings.smtp_host)}


@router.get("/search", response_model=SearchResult, dependencies=[Depends(looking)])
def search(
    name: str = Query(default="", max_length=100), service: str = Query(default="", max_length=100),
    city: str = Query(default="", max_length=100), country: str = Query(default="", pattern=r"^([A-Z]{2})?$"),
    latitude: float | None = Query(default=None, ge=-90, le=90), longitude: float | None = Query(default=None, ge=-180, le=180),
    radius_km: float = Query(default=10, gt=0, le=500), day: date | None = None, from_time: time | None = None,
    to_time: time | None = None, max_price: Decimal | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=1, le=5), open_now: bool = False,
    sort: Literal["best", "distance", "rating", "price"] = "best", db: Session = Depends(get_db),
):
    """Find branches. With a day, only those with a free time are returned."""
    here = latitude is not None and longitude is not None
    query = db.query(Branch, Tenant, TenantSettings).join(Tenant, Tenant.id == Branch.tenant_id).join(
        TenantSettings, TenantSettings.tenant_id == Tenant.id).filter(
        Tenant.status == "active", Branch.active.is_(True), TenantSettings.online_booking.is_(True),
        TenantSettings.listed.is_(True))
    if name.strip():
        query = query.filter(or_(_like(Tenant.name, name.strip()), _like(Branch.name, name.strip())))
    if city.strip():
        query = query.filter(or_(_like(Branch.city, city.strip()), _like(Branch.address, city.strip()),
                                 Branch.postal_code == city.strip()))
    if country:
        query = query.filter(Branch.country_code == country)
    text = service.strip()
    if text:
        wanted = db.query(Service.tenant_id).filter(
            Service.active.is_(True), or_(_like(Service.name, text), _like(Service.category, text)))
        query = query.filter(Branch.tenant_id.in_(wanted))
    if here:  # a box first, so the database can skip most branches
        up = radius_km / 110.0
        query = query.filter(Branch.latitude.between(latitude - up, latitude + up))
        if abs(latitude) + up < 89:
            across = radius_km / (110.0 * cos(radians(abs(latitude) + up)))
            if across < 180 and abs(longitude) + across < 180:
                query = query.filter(Branch.longitude.between(longitude - across, longitude + across))

    rows = [(distance_km(latitude, longitude, float(b.latitude), float(b.longitude))
             if here and b.latitude is not None else None, b, t, s) for b, t, s in query.limit(1000)]
    if here:
        rows = [row for row in rows if row[0] is not None and row[0] <= radius_km]
    stars = averages(db, Review.branch_id.in_([b.id for _, b, _, _ in rows]))
    services_of: dict[UUID, list[Service]] = {}
    for item in db.query(Service).filter(Service.tenant_id.in_({t.id for _, _, t, _ in rows}), Service.active.is_(True)):
        services_of.setdefault(item.tenant_id, []).append(item)
    teams: dict[UUID, set[UUID]] = {}  # services someone at the branch can do
    for person in db.query(Staff).filter(Staff.branch_id.in_([b.id for _, b, _, _ in rows]), Staff.active.is_(True)):
        teams.setdefault(person.branch_id, set()).update(link.service_id for link in person.service_links)

    found = []
    for away, branch, tenant, options in rows:
        rating, count = stars.get(branch.id, (None, 0))
        if (min_rating and (rating or 0) < min_rating) or (open_now and not is_open(branch)):
            continue
        matches = [s for s in services_of.get(tenant.id, []) if offered_at(s, branch.id) and s.id in teams.get(branch.id, ())
                   and (not text or text.casefold() in f"{s.name}\n{s.category or ''}".casefold())
                   and (max_price is None or price_at(s, branch.id) <= max_price)]
        if matches:
            matches.sort(key=lambda s: price_at(s, branch.id))
            found.append((away, rating, count, matches, branch, tenant, options))

    order = {"distance": lambda f: (f[0] is None, f[0] or 0), "rating": lambda f: (-(f[1] or 0), -f[2]),
             "price": lambda f: price_at(f[3][0], f[4].id),
             "best": lambda f: (f[0] is None, round(f[0] or 0), -(f[1] or 0), f[5].name)}
    found.sort(key=order[sort])
    times: dict[UUID, list[str]] = {}
    if day:
        free = []
        for item in found[:MAX_CHECKED]:
            slots = _first_slots(db, item, day, from_time, to_time)
            if slots:
                times[item[4].id] = slots
                free.append(item)
        found = free
    logos = dict(db.query(Photo.tenant_id, Photo.id).filter(Photo.kind == "logo", Photo.tenant_id.in_({f[5].id for f in found})))
    return SearchResult(total=len(found), items=[Found(
        slug=tenant.slug, salon_name=tenant.name, branch_id=branch.id, branch_name=branch.name, address=branch.address,
        city=branch.city, country_code=branch.country_code, latitude=branch.latitude, longitude=branch.longitude,
        distance_km=round(away, 1) if away is not None else None, logo_id=logos.get(tenant.id), rating=rating,
        reviews=count, open_now=is_open(branch), currency_code=tenant.currency_code,
        services=[FoundService(id=s.id, name=s.name, price=price_at(s, branch.id), duration_minutes=s.duration_minutes)
                  for s in matches[:4]],
        slots=times.get(branch.id, []),
    ) for away, rating, count, matches, branch, tenant, _ in found[:MAX_RESULTS]])


def _first_slots(db: Session, item: tuple, day: date, from_time: time | None, to_time: time | None) -> list[str]:
    """Up to four free start times for the cheapest matching service."""
    _, _, _, matches, branch, _, options = item
    earliest, latest = f"{from_time or time(0):%H:%M}", f"{to_time or time(23, 59):%H:%M}"
    service, slots = matches[0], set()
    for person in _able_staff(db, branch, [service.id], None):
        slots.update(slot for slot in _free(db, options, branch, person, day, service.duration_minutes, service.buffer_minutes)
                     if earliest <= slot <= latest)
    return sorted(slots)[:4]


@router.get("/salons/{slug}/page", response_model=SalonPage, dependencies=[Depends(looking)])
def salon_page(slug: str, db: Session = Depends(get_db)):
    tenant = db.query(Tenant).filter(Tenant.slug == slug, Tenant.status == "active").first()
    options = salon_settings(db, tenant.id) if tenant else None
    if not options or not options.online_booking:
        raise HTTPException(404, "Salon not found")
    branches = db.query(Branch).filter(Branch.tenant_id == tenant.id, Branch.active.is_(True)).order_by(Branch.created_at).all()
    stars = averages(db, Review.tenant_id == tenant.id)
    rating, count = overall(list(stars.values()))
    names = {branch.id: branch for branch in db.query(Branch).filter(Branch.tenant_id == tenant.id)}
    latest = db.query(Review).filter(Review.tenant_id == tenant.id).order_by(Review.created_at.desc()).limit(30)
    services = db.query(Service).filter(Service.tenant_id == tenant.id, Service.active.is_(True)).order_by(Service.category, Service.name)
    pictures = photos_of(db, tenant.id)

    def special(branch: Branch) -> list[str]:
        today = datetime.now(branch_zone(branch)).date()
        return [f"{d.day.isoformat()}: {f'{d.opens:%H:%M} – {d.closes:%H:%M}' if d.opens else 'Closed'}{f' ({d.note})' if d.note else ''}"
                for d in branch.special_days if today <= d.day <= today + timedelta(days=60)]

    return SalonPage(
        slug=tenant.slug, name=tenant.name, about=options.about, website=options.website, currency_code=tenant.currency_code,
        logo_id=next((p.id for p in pictures if p.kind == "logo"), None),
        gallery=[p.id for p in pictures if p.kind == "gallery"], rating=rating, review_count=count,
        branches=[PageBranch(
            id=b.id, name=b.name, phone=b.phone, whatsapp=b.whatsapp, address=b.address, city=b.city, latitude=b.latitude, longitude=b.longitude,
            timezone_id=b.timezone_id, hours=b.hours, special_days=special(b), open_now=is_open(b),
            rating=stars.get(b.id, (None, 0))[0], reviews=stars.get(b.id, (None, 0))[1]) for b in branches],
        services=[FoundService(id=s.id, name=s.name, price=min(price_at(s, b.id) for b in branches if offered_at(s, b.id)),
                               duration_minutes=s.duration_minutes) for s in services if any(offered_at(s, b.id) for b in branches)],
        reviews=[PublicReview(author=r.author, rating=r.rating, comment=r.comment, reply=r.reply,
                              branch_name=names[r.branch_id].name, day=to_local(r.created_at, branch_zone(names[r.branch_id]))[:10])
                 for r in latest],
    )


_places: OrderedDict[str, list[Place]] = OrderedDict()
_asking = threading.Lock()
_last_asked = 0.0


@router.get("/geocode", response_model=list[Place], dependencies=[Depends(geocode_limit)])
def geocode(q: str = Query(min_length=3, max_length=200)):
    """Turn an address into map positions. Results are remembered, and the map service is asked once a second at most."""
    global _last_asked
    if not settings.geocoder_url:
        raise HTTPException(503, "Address search is switched off")
    key = " ".join(q.casefold().split())
    if key in _places:
        return _places[key]
    if not _asking.acquire(timeout=8):
        raise HTTPException(503, "Address search is busy. Try again in a moment.")
    try:
        clock.sleep(max(0.0, _last_asked + 1.1 - clock.monotonic()))
        reply = httpx.get(settings.geocoder_url, params={"q": q, "format": "jsonv2", "limit": 5}, timeout=8,
                          headers={"User-Agent": f"SalonSphere/0.8 ({settings.public_url})"})
        reply.raise_for_status()
        places = [Place(label=item["display_name"], latitude=float(item["lat"]), longitude=float(item["lon"]))
                  for item in reply.json()]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as error:
        raise HTTPException(502, "The address search did not answer. Try again, or use your location.") from error
    finally:
        _last_asked = clock.monotonic()
        _asking.release()
    _places[key] = places
    while len(_places) > 2000:
        _places.popitem(last=False)
    return places
