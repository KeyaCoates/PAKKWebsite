#!/usr/bin/env python3
"""
Fetch active rental listings from RentCast, add community + safety-services data from
OpenStreetMap (via the free Overpass API), score each listing on 5 vibes, and save listings.json.

Run:   RENTCAST_API_KEY=your_key python3 fetch_listings.py        (Mac/Linux)
       $env:RENTCAST_API_KEY="your_key"; python fetch_listings.py  (Windows PowerShell)

RentCast cost: ONE request per ZIP code (the free plan allows 50 requests a month).
OpenStreetMap/Overpass is free and needs no key. If it is down, listings are still saved
(just without community data) so a refresh never breaks the site.
"""
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from bisect import bisect_left, bisect_right
from datetime import datetime, timezone

API_URL = "https://api.rentcast.io/v1/listings/rental/long-term"
ZIP_CODES = ["07030", "07302", "07310", "07307", "07086", "07087"]  # Hoboken + nearby Hudson County
PER_ZIP_LIMIT = 200      # max listings kept per ZIP (keeps listings.json a reasonable size)
MAX_REQUESTS = 8         # safety cap so a typo can never burn through your RentCast quota
OUTPUT = "listings.json"

OVERPASS_URLS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
USER_AGENT = "PAKK-student-project/1.0"
RADIUS_M = 800           # about a 10-minute walk
LAMP_RADIUS_M = 400
BBOX_PAD = 0.02          # degrees (about 2 km) so nearby police/fire/hospital are found
CELL = 0.01              # grid cell size in degrees, for fast lookups

VIBES = ["Walkable & lively", "Quiet & residential", "Nightlife & dining", "Green & outdoorsy", "Family-friendly"]
COUNT_KEYS = ["cafes", "restaurants", "bars", "grocery", "transit", "parks", "playgrounds", "sports",
              "schools", "libraries", "pharmacies", "clinics", "culture", "lamps"]
CAT_TO_KEY = {"cafe": "cafes", "restaurant": "restaurants", "bar": "bars", "grocery": "grocery",
              "transit": "transit", "park": "parks", "playground": "playgrounds", "sports": "sports",
              "school": "schools", "library": "libraries", "pharmacy": "pharmacies", "clinic": "clinics",
              "culture": "culture", "lamp": "lamps"}


# ---------------------------------------------------------------- RentCast
def fetch_zip(zip_code, api_key):
    query = urllib.parse.urlencode({"zipCode": zip_code, "status": "Active", "limit": PER_ZIP_LIMIT})
    req = urllib.request.Request(
        f"{API_URL}?{query}",
        headers={"X-Api-Key": api_key, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as e:
        sys.exit(f"RentCast returned HTTP {e.code}: {e.read().decode(errors='ignore')[:300]}")
    except urllib.error.URLError as e:
        sys.exit(f"Network error: {e.reason}")


def simplify(raw):
    office = raw.get("listingOffice") or {}
    return {
        "id": raw.get("id"),
        "address": raw.get("formattedAddress"),
        "street": raw.get("addressLine1"),
        "unit": raw.get("addressLine2"),
        "city": raw.get("city"),
        "zip": raw.get("zipCode"),
        "lat": raw.get("latitude"),
        "lng": raw.get("longitude"),
        "type": raw.get("propertyType"),
        "beds": raw.get("bedrooms"),
        "baths": raw.get("bathrooms"),
        "sqft": raw.get("squareFootage"),
        "rent": raw.get("price"),
        "daysOnMarket": raw.get("daysOnMarket"),
        "listedDate": (raw.get("listedDate") or "")[:10] or None,
        "yearBuilt": raw.get("yearBuilt"),
        "office": office.get("name"),
        "officePhone": office.get("phone"),
        "website": office.get("website"),
        "agentWebsite": (raw.get("listingAgent") or {}).get("website"),
        "vibe": None,
        "vibeScores": None,
        "community": None,
        "safety": None,
    }


# ---------------------------------------------------------------- OpenStreetMap
def overpass_query(south, west, north, east):
    b = f"({south:.5f},{west:.5f},{north:.5f},{east:.5f})"
    return f"""[out:json][timeout:150];
(
  nwr["amenity"~"^(cafe|restaurant|fast_food|bar|pub|nightclub|biergarten|school|kindergarten|library|pharmacy|clinic|hospital|police|fire_station|community_centre|arts_centre|theatre|cinema|ferry_terminal)$"]{b};
  nwr["shop"~"^(supermarket|convenience|greengrocer|bakery|books|art|music)$"]{b};
  nwr["leisure"~"^(park|garden|dog_park|playground|fitness_centre|sports_centre|pitch)$"]{b};
  nwr["tourism"~"^(gallery|museum)$"]{b};
  nwr["highway"~"^(bus_stop|street_lamp)$"]{b};
  nwr["railway"~"^(station|tram_stop)$"]{b};
);
out center;"""


def fetch_overpass(query):
    body = urllib.parse.urlencode({"data": query}).encode()
    for url in OVERPASS_URLS:
        req = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=200) as resp:
                return json.load(resp)
        except Exception as e:  # network error, timeout, server busy, bad JSON...
            print(f"Overpass server failed ({url}): {e}")
    return None


def categorize(tags):
    a, sh, le = tags.get("amenity"), tags.get("shop"), tags.get("leisure")
    to, hw, rw = tags.get("tourism"), tags.get("highway"), tags.get("railway")
    cats = []
    if a == "cafe":
        cats.append("cafe")
    elif a in ("restaurant", "fast_food"):
        cats.append("restaurant")
    elif a in ("bar", "pub", "nightclub", "biergarten"):
        cats.append("bar")
    elif a in ("school", "kindergarten"):
        cats.append("school")
    elif a == "library":
        cats.append("library")
    elif a == "pharmacy":
        cats.append("pharmacy")
    elif a == "clinic":
        cats.append("clinic")
    elif a == "hospital":
        cats += ["clinic", "hospital"]
    elif a == "police":
        cats.append("police")
    elif a == "fire_station":
        cats.append("fire")
    elif a in ("community_centre", "arts_centre", "theatre", "cinema"):
        cats.append("culture")
    elif a == "ferry_terminal":
        cats.append("transit")
    if sh in ("supermarket", "convenience", "greengrocer"):
        cats.append("grocery")
    elif sh in ("books", "art", "music"):
        cats.append("culture")
    if le in ("park", "garden", "dog_park"):
        cats.append("park")
    elif le == "playground":
        cats.append("playground")
    elif le in ("fitness_centre", "sports_centre", "pitch"):
        cats.append("sports")
    if to in ("gallery", "museum"):
        cats.append("culture")
    if hw == "bus_stop":
        cats.append("transit")
    elif hw == "street_lamp":
        cats.append("lamp")
    if rw in ("station", "tram_stop"):
        cats.append("transit")
    return cats


def meters(lat1, lng1, lat2, lng2):
    dy = (lat2 - lat1) * 110540.0
    dx = (lng2 - lng1) * 111320.0 * math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot(dx, dy)


def raw_vibe_scores(c):
    food = c["cafes"] + c["restaurants"]
    return {
        "Walkable & lively": food + 3 * c["grocery"] + 1.5 * c["transit"] + c["pharmacies"],
        "Nightlife & dining": 3 * c["bars"] + c["restaurants"],
        "Green & outdoorsy": 2 * c["parks"] + 0.5 * c["playgrounds"] + c["sports"],
        # "Quiet" is a proxy: fewer bars and restaurants nearby. It is NOT a noise measurement.
        "Quiet & residential": -(3 * c["bars"] + food),
        "Family-friendly": 3 * c["schools"] + 2 * c["playgrounds"] + c["parks"] + 2 * c["libraries"] + c["clinics"] + c["pharmacies"],
    }


def percentile_ranks(values):
    srt = sorted(values)
    n = len(srt)
    return [round(100 * (bisect_left(srt, v) + bisect_right(srt, v)) / 2 / n) for v in values]


def add_community(listings):
    """Adds counts, safety services, and vibe scores. Returns True on success."""
    pts = [l for l in listings if isinstance(l["lat"], (int, float)) and isinstance(l["lng"], (int, float))]
    if not pts:
        return False
    south = min(l["lat"] for l in pts) - BBOX_PAD
    north = max(l["lat"] for l in pts) + BBOX_PAD
    west = min(l["lng"] for l in pts) - BBOX_PAD
    east = max(l["lng"] for l in pts) + BBOX_PAD
    print("Asking OpenStreetMap for nearby places (this can take up to a minute)...")
    data = fetch_overpass(overpass_query(south, west, north, east))
    if not data:
        print("WARNING: could not get OpenStreetMap data. Saving listings without community info.")
        return False

    grid, services = {}, {"police": [], "fire": [], "hospital": []}
    total = 0
    for el in data.get("elements", []):
        la, lo = el.get("lat"), el.get("lon")
        if la is None:
            c = el.get("center") or {}
            la, lo = c.get("lat"), c.get("lon")
        if la is None or lo is None:
            continue
        for cat in categorize(el.get("tags") or {}):
            total += 1
            if cat in services:
                services[cat].append((la, lo))
            else:
                grid.setdefault((int(la // CELL), int(lo // CELL)), []).append((cat, la, lo))
    print(f"OpenStreetMap returned {total} places.")

    for l in pts:
        counts = {k: 0 for k in COUNT_KEYS}
        gy, gx = int(l["lat"] // CELL), int(l["lng"] // CELL)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                for cat, la, lo in grid.get((gy + dy, gx + dx), ()):
                    d = meters(l["lat"], l["lng"], la, lo)
                    limit = LAMP_RADIUS_M if cat == "lamp" else RADIUS_M
                    if d <= limit:
                        counts[CAT_TO_KEY[cat]] += 1
        l["community"] = counts
        safety = {}
        for name in ("police", "fire", "hospital"):
            dists = [meters(l["lat"], l["lng"], la, lo) for la, lo in services[name]]
            safety[name + "M"] = int(round(min(dists) / 10.0)) * 10 if dists else None
        l["safety"] = safety

    # Vibe score = percentile rank among all listings in this dataset (0-100)
    raws = [raw_vibe_scores(l["community"]) for l in pts]
    for l in pts:
        l["vibeScores"] = {}
    for vibe in VIBES:
        ranks = percentile_ranks([r[vibe] for r in raws])
        for l, rank in zip(pts, ranks):
            l["vibeScores"][vibe] = rank
    for l in pts:
        l["vibe"] = max(VIBES, key=lambda v: l["vibeScores"][v])
    return True


# ---------------------------------------------------------------- main
def main():
    api_key = os.environ.get("RENTCAST_API_KEY")
    if not api_key:
        sys.exit("Set the RENTCAST_API_KEY environment variable first.")
    if len(ZIP_CODES) > MAX_REQUESTS:
        sys.exit(f"ZIP_CODES has {len(ZIP_CODES)} entries but MAX_REQUESTS is {MAX_REQUESTS}.")

    by_id = {}
    for z in ZIP_CODES:
        raw_list = fetch_zip(z, api_key)
        print(f"{z}: {len(raw_list)} listings")
        for r in raw_list:
            s = simplify(r)
            if s["id"] and s["address"] and s["rent"]:
                by_id[s["id"]] = s
    listings = list(by_id.values())

    got_osm = add_community(listings)

    out = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "RentCast",
        "communitySource": "OpenStreetMap contributors (Overpass API)" if got_osm else None,
        "communityRadiusM": RADIUS_M,
        "zips": ZIP_CODES,
        "count": len(listings),
        "listings": listings,
    }
    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(out, f, separators=(",", ":"))
    print(f"Saved {len(listings)} listings to {OUTPUT}" + ("" if got_osm else " (without community data)"))


if __name__ == "__main__":
    main()