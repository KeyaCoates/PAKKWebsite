#!/usr/bin/env python3
"""
Fetch active rental listings from the RentCast API and save them to listings.json.

Run:   RENTCAST_API_KEY=your_key python3 fetch_listings.py        (Mac/Linux)
       $env:RENTCAST_API_KEY="your_key"; python fetch_listings.py  (Windows PowerShell)

Uses ONE API request per ZIP code (up to 500 listings each).
The free plan allows 50 requests/month, so this stays far under the limit.
"""
import json
import math
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_URL = "https://api.rentcast.io/v1/listings/rental/long-term"
ZIP_CODES = ["07030"]   # Hoboken, NJ. Each ZIP costs one request. Keep this list short.
MAX_REQUESTS = 3        # safety cap so a typo can never burn through your quota
OUTPUT = "listings.json"

# Vibe is NOT in the API data. We assign each listing the vibe of the nearest anchor point.
# These coordinates are APPROXIMATE. Right-click the spot in Google Maps, click the
# coordinates at the top of the menu to copy them, and paste the exact values here.
VIBE_ANCHORS = {
    "Nightlife & dining":   (40.7385, -74.0300),  # Washington St near 1st-3rd
    "Walkable & lively":    (40.7435, -74.0290),  # Washington St near 7th-9th
    "Green & outdoorsy":    (40.7450, -74.0245),  # waterfront walkway / Stevens area
    "Quiet & residential":  (40.7500, -74.0310),  # uptown blocks
    "Family-friendly":      (40.7415, -74.0340),  # around Church Square Park
}


def nearest_vibe(lat, lng):
    if lat is None or lng is None:
        return None
    best, best_d = None, float("inf")
    for vibe, (a_lat, a_lng) in VIBE_ANCHORS.items():
        # flat-earth distance is accurate enough at city scale
        d = math.hypot(lat - a_lat, (lng - a_lng) * math.cos(math.radians(lat)))
        if d < best_d:
            best, best_d = vibe, d
    return best


def fetch_zip(zip_code, api_key):
    query = urllib.parse.urlencode({"zipCode": zip_code, "status": "Active", "limit": 500})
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
        "vibe": nearest_vibe(raw.get("latitude"), raw.get("longitude")),
    }


def main():
    api_key = os.environ.get("RENTCAST_API_KEY")
    if not api_key:
        sys.exit("Set the RENTCAST_API_KEY environment variable first.")
    if len(ZIP_CODES) > MAX_REQUESTS:
        sys.exit(f"ZIP_CODES has {len(ZIP_CODES)} entries but MAX_REQUESTS is {MAX_REQUESTS}.")

    listings = []
    for z in ZIP_CODES:
        raw_list = fetch_zip(z, api_key)
        print(f"{z}: {len(raw_list)} listings")
        listings.extend(simplify(r) for r in raw_list)

    # keep only listings that have what the site needs to show and filter
    listings = [l for l in listings if l["id"] and l["address"] and l["rent"]]

    out = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "RentCast",
        "count": len(listings),
        "listings": listings,
    }
    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"Saved {len(listings)} listings to {OUTPUT}")


if __name__ == "__main__":
    main()