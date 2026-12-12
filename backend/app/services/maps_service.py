"""Google Maps Platform Integration (Routes API, Places API, Geocoding API)
with transparent Development Mode fallback when GOOGLE_MAPS_API_KEY is unset.

SCIENTIFIC & RELIABILITY RULE:
Never claim live traffic data when the Google Routes API has not supplied it.
Development mode responses explicitly mark traffic_data_source as
'development_mode_estimate' and is_live_traffic as False.
"""

from __future__ import annotations

import hashlib
import math
from typing import Any, Optional

import httpx

from ..config import settings

# Curated fallback coordinates for common Indian cities for seamless dev-mode testing
_KNOWN_LOCATIONS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "mysuru": (12.2958, 76.6394),
    "mysore": (12.2958, 76.6394),
    "chennai": (13.0827, 80.2707),
    "hyderabad": (17.3850, 78.4867),
    "mumbai": (19.0760, 72.8777),
    "pune": (18.5204, 73.8567),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "jaipur": (26.9124, 75.7873),
    "kochi": (9.9312, 76.2673),
    "ahmedabad": (23.0225, 72.5714),
    "kolkata": (22.5726, 88.3639),
    "coimbatore": (11.0168, 76.9558),
    "indore": (22.7196, 75.8577),
    "chandigarh": (30.7333, 76.7794),
    "surat": (21.1702, 72.8311),
    "lucknow": (26.8467, 80.9462),
    "nagpur": (21.1458, 79.0882),
    "visakhapatnam": (17.6868, 83.2185),
    "thiruvananthapuram": (8.5241, 76.9366),
    "mangaluru": (12.9141, 74.8560),
    "hubballi": (15.3647, 75.1240),
    "nashik": (19.9975, 73.7898),
    "vadodara": (22.3072, 73.1812),
    "vijayawada": (16.5062, 80.6480),
    "bhopal": (23.2599, 77.4126),
    "patna": (25.5941, 85.1376),
    "bhubaneswar": (20.2961, 85.8245),
    "guwahati": (26.1445, 91.7362),
    "madurai": (9.9252, 78.1198),
    "mysore palace": (12.3052, 76.6552),
    "bengaluru airport": (13.1986, 77.7066),
    "electronic city, bengaluru": (12.8452, 77.6602),
    "whitefield, bengaluru": (12.9698, 77.7500),
    "bandra, mumbai": (19.0596, 72.8295),
    "hitech city, hyderabad": (17.4435, 78.3772),
    "t. nagar, chennai": (13.0418, 80.2341),
}

_SUGGESTION_LABELS: list[dict[str, Any]] = [
    {"description": "Bengaluru, Karnataka, India", "main_text": "Bengaluru", "secondary_text": "Karnataka, India", "lat": 12.9716, "lng": 77.5946},
    {"description": "Mysuru, Karnataka, India", "main_text": "Mysuru", "secondary_text": "Karnataka, India", "lat": 12.2958, "lng": 76.6394},
    {"description": "Chennai, Tamil Nadu, India", "main_text": "Chennai", "secondary_text": "Tamil Nadu, India", "lat": 13.0827, "lng": 80.2707},
    {"description": "Hyderabad, Telangana, India", "main_text": "Hyderabad", "secondary_text": "Telangana, India", "lat": 17.3850, "lng": 78.4867},
    {"description": "Mumbai, Maharashtra, India", "main_text": "Mumbai", "secondary_text": "Maharashtra, India", "lat": 19.0760, "lng": 72.8777},
    {"description": "Pune, Maharashtra, India", "main_text": "Pune", "secondary_text": "Maharashtra, India", "lat": 18.5204, "lng": 73.8567},
    {"description": "New Delhi, Delhi, India", "main_text": "New Delhi", "secondary_text": "Delhi, India", "lat": 28.6139, "lng": 77.2090},
    {"description": "Jaipur, Rajasthan, India", "main_text": "Jaipur", "secondary_text": "Rajasthan, India", "lat": 26.9124, "lng": 75.7873},
    {"description": "Kochi, Kerala, India", "main_text": "Kochi", "secondary_text": "Kerala, India", "lat": 9.9312, "lng": 76.2673},
    {"description": "Ahmedabad, Gujarat, India", "main_text": "Ahmedabad", "secondary_text": "Gujarat, India", "lat": 23.0225, "lng": 72.5714},
    {"description": "Kolkata, West Bengal, India", "main_text": "Kolkata", "secondary_text": "West Bengal, India", "lat": 22.5726, "lng": 88.3639},
    {"description": "Coimbatore, Tamil Nadu, India", "main_text": "Coimbatore", "secondary_text": "Tamil Nadu, India", "lat": 11.0168, "lng": 76.9558},
    {"description": "Indore, Madhya Pradesh, India", "main_text": "Indore", "secondary_text": "Madhya Pradesh, India", "lat": 22.7196, "lng": 75.8577},
    {"description": "Chandigarh, India", "main_text": "Chandigarh", "secondary_text": "Punjab / Haryana, India", "lat": 30.7333, "lng": 76.7794},
    {"description": "Surat, Gujarat, India", "main_text": "Surat", "secondary_text": "Gujarat, India", "lat": 21.1702, "lng": 72.8311},
    {"description": "Lucknow, Uttar Pradesh, India", "main_text": "Lucknow", "secondary_text": "Uttar Pradesh, India", "lat": 26.8467, "lng": 80.9462},
    {"description": "Nagpur, Maharashtra, India", "main_text": "Nagpur", "secondary_text": "Maharashtra, India", "lat": 21.1458, "lng": 79.0882},
    {"description": "Visakhapatnam, Andhra Pradesh, India", "main_text": "Visakhapatnam", "secondary_text": "Andhra Pradesh, India", "lat": 17.6868, "lng": 83.2185},
    {"description": "Thiruvananthapuram, Kerala, India", "main_text": "Thiruvananthapuram", "secondary_text": "Kerala, India", "lat": 8.5241, "lng": 76.9366},
    {"description": "Mangaluru, Karnataka, India", "main_text": "Mangaluru", "secondary_text": "Karnataka, India", "lat": 12.9141, "lng": 74.8560},
    {"description": "Hubballi, Karnataka, India", "main_text": "Hubballi", "secondary_text": "Karnataka, India", "lat": 15.3647, "lng": 75.1240},
    {"description": "Nashik, Maharashtra, India", "main_text": "Nashik", "secondary_text": "Maharashtra, India", "lat": 19.9975, "lng": 73.7898},
    {"description": "Kempegowda International Airport, Bengaluru", "main_text": "Bengaluru Airport", "secondary_text": "Devanahalli, Karnataka", "lat": 13.1986, "lng": 77.7066},
    {"description": "Electronic City, Bengaluru", "main_text": "Electronic City", "secondary_text": "Bengaluru, Karnataka", "lat": 12.8452, "lng": 77.6602},
    {"description": "Whitefield, Bengaluru", "main_text": "Whitefield", "secondary_text": "Bengaluru, Karnataka", "lat": 12.9698, "lng": 77.7500},
]


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def _deterministic_coords(place_name: str) -> tuple[float, float]:
    key = place_name.strip().lower()
    for known, coords in _KNOWN_LOCATIONS.items():
        if known in key:
            return coords
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    lat = 10.0 + (int(digest[:4], 16) % 1800) / 100.0
    lng = 72.0 + (int(digest[4:8], 16) % 1400) / 100.0
    return (round(lat, 5), round(lng, 5))


async def geocode_place(place_name: str) -> dict[str, Any]:
    if settings.google_maps_live_enabled:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    "https://maps.googleapis.com/maps/api/geocode/json",
                    params={"address": place_name, "key": settings.GOOGLE_MAPS_API_KEY},
                )
                data = resp.json()
                if data.get("status") == "OK" and data.get("results"):
                    loc = data["results"][0]["geometry"]["location"]
                    return {
                        "lat": float(loc["lat"]),
                        "lng": float(loc["lng"]),
                        "formatted_address": data["results"][0]["formatted_address"],
                        "source": "google_geocoding_api",
                    }
        except Exception:
            pass

    lat, lng = _deterministic_coords(place_name)
    return {
        "lat": lat,
        "lng": lng,
        "formatted_address": place_name,
        "source": "development_mode_geocoder",
    }


async def autocomplete_places(query: str) -> dict[str, Any]:
    """Return Google Places Autocomplete predictions or Development Mode Indian suggestions."""
    q = query.strip()
    if not q:
        return {
            "mode": "google_places_live" if settings.google_maps_live_enabled else "development_mode",
            "is_live": settings.google_maps_live_enabled,
            "predictions": _SUGGESTION_LABELS[:8],
        }

    if settings.google_maps_live_enabled:
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                resp = await client.get(
                    "https://maps.googleapis.com/maps/api/place/autocomplete/json",
                    params={
                        "input": q,
                        "components": "country:in",
                        "key": settings.GOOGLE_MAPS_API_KEY,
                    },
                )
                data = resp.json()
                if data.get("status") in {"OK", "ZERO_RESULTS"}:
                    preds = []
                    for item in data.get("predictions", [])[:8]:
                        fmt = item.get("structured_formatting", {})
                        preds.append(
                            {
                                "place_id": item.get("place_id"),
                                "description": item.get("description", ""),
                                "main_text": fmt.get("main_text", item.get("description", "")),
                                "secondary_text": fmt.get("secondary_text", ""),
                            }
                        )
                    return {"mode": "google_places_live", "is_live": True, "predictions": preds}
        except Exception:
            pass

    ql = q.lower()
    matches = [p for p in _SUGGESTION_LABELS if ql in p["description"].lower() or ql in p["main_text"].lower()]
    return {
        "mode": "development_mode",
        "is_live": False,
        "notice": "Development Mode location directory (configure GOOGLE_MAPS_API_KEY for live Google Places Autocomplete).",
        "predictions": matches[:8],
    }


async def calculate_road_distance(
    origin_name: str,
    destination_name: str,
    origin_lat: Optional[float] = None,
    origin_lng: Optional[float] = None,
    destination_lat: Optional[float] = None,
    destination_lng: Optional[float] = None,
) -> dict[str, Any]:
    """Calculate road distance and duration using Google Routes API or Development Mode estimate."""
    bundle = await fetch_route_candidates(
        origin_name=origin_name,
        destination_name=destination_name,
        origin_lat=origin_lat,
        origin_lng=origin_lng,
        destination_lat=destination_lat,
        destination_lng=destination_lng,
    )
    primary = bundle["candidates"][0]
    return {
        "mode": bundle["mode"],
        "is_live_distance": bundle["is_live_traffic"],
        "notice": bundle.get("notice"),
        "origin": bundle["origin"],
        "destination": bundle["destination"],
        "distance_km": primary["distance_km"],
        "duration_minutes": primary["duration_minutes"],
        "summary": primary["summary"],
    }


async def fetch_route_candidates(
    origin_name: str,
    destination_name: str,
    origin_lat: Optional[float] = None,
    origin_lng: Optional[float] = None,
    destination_lat: Optional[float] = None,
    destination_lng: Optional[float] = None,
) -> dict[str, Any]:
    """Fetch 3 candidate routes via Google Routes API or Development Mode simulator."""
    if origin_lat is None or origin_lng is None:
        o_geo = await geocode_place(origin_name)
        origin_lat, origin_lng = o_geo["lat"], o_geo["lng"]
    if destination_lat is None or destination_lng is None:
        d_geo = await geocode_place(destination_name)
        destination_lat, destination_lng = d_geo["lat"], d_geo["lng"]

    # Attempt live Google Routes API v2 if API key is configured
    if settings.google_maps_live_enabled:
        try:
            headers = {
                "Content-Type": "application/json",
                "X-Goog-Api-Key": settings.GOOGLE_MAPS_API_KEY,
                "X-Goog-FieldMask": (
                    "routes.duration,routes.staticDuration,routes.distanceMeters,"
                    "routes.polyline.encodedPolyline,routes.description,routes.travelAdvisory"
                ),
            }
            payload = {
                "origin": {"location": {"latLng": {"latitude": origin_lat, "longitude": origin_lng}}},
                "destination": {"location": {"latLng": {"latitude": destination_lat, "longitude": destination_lng}}},
                "travelMode": "DRIVE",
                "routingPreference": "TRAFFIC_AWARE_OPTIMAL",
                "computeAlternativeRoutes": True,
                "routeModifiers": {"avoidTolls": False},
            }
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    "https://routes.googleapis.com/directions/v2:computeRoutes",
                    headers=headers,
                    json=payload,
                )
                if resp.status_code == 200:
                    data = resp.json()
                    raw_routes = data.get("routes", [])
                    if raw_routes:
                        parsed = []
                        for idx, r in enumerate(raw_routes[:3]):
                            dist_km = round(float(r.get("distanceMeters", 10000)) / 1000.0, 2)
                            dur_sec = float(str(r.get("duration", "1200s")).rstrip("s"))
                            static_sec = float(str(r.get("staticDuration", f"{dur_sec}s")).rstrip("s"))
                            delay_ratio = dur_sec / max(1.0, static_sec)
                            traffic_lvl = "heavy" if delay_ratio > 1.3 else ("moderate" if delay_ratio > 1.12 else "low")
                            avg_speed = round(max(15.0, dist_km / max(0.05, dur_sec / 3600.0)), 1)
                            parsed.append(
                                {
                                    "summary": r.get("description") or f"Google Route {idx + 1}",
                                    "distance_km": dist_km,
                                    "duration_minutes": round(dur_sec / 60.0, 1),
                                    "avg_speed_kmh": avg_speed,
                                    "traffic_condition": traffic_lvl,
                                    "road_type": "highway" if avg_speed >= 55 else ("mixed" if avg_speed >= 35 else "city"),
                                    "road_gradient": "flat",
                                    "polyline": r.get("polyline", {}).get("encodedPolyline"),
                                }
                            )
                        return {
                            "mode": "google_routes_live",
                            "is_live_traffic": True,
                            "origin": {"name": origin_name, "lat": origin_lat, "lng": origin_lng},
                            "destination": {"name": destination_name, "lat": destination_lat, "lng": destination_lng},
                            "candidates": parsed,
                        }
        except Exception:
            pass

    # Clearly labelled Development Mode fallback (NO fabricated live traffic claims)
    straight_km = _haversine_km(origin_lat, origin_lng, destination_lat, destination_lng)
    base_km = round(max(6.0, straight_km * 1.24), 2)

    candidates = [
        {
            "summary": "Express Corridor / Ring Road (Estimated Fastest)",
            "distance_km": round(base_km * 1.03, 2),
            "duration_minutes": round((base_km * 1.03 / 54.0) * 60.0, 1),
            "avg_speed_kmh": 54.0,
            "traffic_condition": "moderate",
            "road_type": "highway",
            "road_gradient": "flat",
            "polyline": None,
        },
        {
            "summary": "Steady-Flow Bypass Route (Estimated Fuel Saver)",
            "distance_km": round(base_km * 1.07, 2),
            "duration_minutes": round((base_km * 1.07 / 46.0) * 60.0, 1),
            "avg_speed_kmh": 46.0,
            "traffic_condition": "low",
            "road_type": "mixed",
            "road_gradient": "flat",
            "polyline": None,
        },
        {
            "summary": "Direct City Arterial Route (Shortest Distance, Stop-and-Go)",
            "distance_km": round(base_km * 0.96, 2),
            "duration_minutes": round((base_km * 0.96 / 28.0) * 60.0, 1),
            "avg_speed_kmh": 28.0,
            "traffic_condition": "heavy",
            "road_type": "city",
            "road_gradient": "flat",
            "polyline": None,
        },
    ]

    return {
        "mode": "development_mode",
        "is_live_traffic": False,
        "notice": (
            "Running in Development Mode because GOOGLE_MAPS_API_KEY is not configured. "
            "Traffic conditions shown are modelled estimates, not live traffic telemetry."
        ),
        "origin": {"name": origin_name, "lat": origin_lat, "lng": origin_lng},
        "destination": {"name": destination_name, "lat": destination_lat, "lng": destination_lng},
        "candidates": candidates,
    }


def _infer_company(station_name: str) -> str:
    n = station_name.lower()
    if "bharat" in n or "bpcl" in n:
        return "Bharat Petroleum (BPCL)"
    if "indian oil" in n or "iocl" in n or "indianoil" in n:
        return "Indian Oil (IOCL)"
    if "hindustan" in n or "hpcl" in n or "hp " in n:
        return "Hindustan Petroleum (HPCL)"
    if "nayara" in n or "essar" in n:
        return "Nayara Energy"
    if "reliance" in n or "jio-bp" in n or "jiobp" in n:
        return "Reliance (Jio-bp)"
    return "Other Fuel Station"


async def find_fuel_stations(
    lat: Optional[float] = None,
    lng: Optional[float] = None,
    query_location: Optional[str] = None,
    company_filter: Optional[str] = None,
    radius_m: int = 8000,
) -> dict[str, Any]:
    """Find fuel stations via Google Places API or Development Mode directory."""
    if (lat is None or lng is None) and query_location:
        geo = await geocode_place(query_location)
        lat, lng = geo["lat"], geo["lng"]
    if lat is None or lng is None:
        lat, lng = 12.9716, 77.5946

    if settings.google_maps_live_enabled:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(
                    "https://maps.googleapis.com/maps/api/place/nearbysearch/json",
                    params={
                        "location": f"{lat},{lng}",
                        "radius": radius_m,
                        "type": "gas_station",
                        "keyword": company_filter or "petrol diesel fuel station",
                        "key": settings.GOOGLE_MAPS_API_KEY,
                    },
                )
                data = resp.json()
                if data.get("status") in {"OK", "ZERO_RESULTS"}:
                    stations = []
                    for place in data.get("results", [])[:15]:
                        p_loc = place["geometry"]["location"]
                        dist = round(_haversine_km(lat, lng, p_loc["lat"], p_loc["lng"]), 2)
                        name = place.get("name", "Fuel Station")
                        comp = _infer_company(name)
                        if company_filter and company_filter.lower() not in comp.lower() and company_filter.lower() not in name.lower():
                            continue
                        open_now = place.get("opening_hours", {}).get("open_now")
                        stations.append(
                            {
                                "name": name,
                                "company": comp,
                                "address": place.get("vicinity", "Location via Google Places"),
                                "lat": p_loc["lat"],
                                "lng": p_loc["lng"],
                                "distance_km": dist,
                                "operating_hours": "Open Now" if open_now is True else ("Closed" if open_now is False else "Hours unavailable"),
                                "directions_url": f"https://www.google.com/maps/dir/?api=1&destination={p_loc['lat']},{p_loc['lng']}",
                            }
                        )
                    return {
                        "mode": "google_places_live",
                        "search_center": {"lat": lat, "lng": lng},
                        "stations": sorted(stations, key=lambda s: s["distance_km"]),
                    }
        except Exception:
            pass

    # Development Mode sample stations anchored around search coordinates
    sample_offsets = [
        ("BPCL Highway COCO Fuel Station", "Bharat Petroleum (BPCL)", 0.011, 0.008, "Open 24 Hours"),
        ("IndianOil XP95 & CNG Pump", "Indian Oil (IOCL)", -0.015, 0.012, "06:00 AM - 11:00 PM"),
        ("HPCL Club HP Energy Station", "Hindustan Petroleum (HPCL)", 0.022, -0.014, "Open 24 Hours"),
        ("Nayara Energy Retail Outlet", "Nayara Energy", -0.028, -0.019, "06:00 AM - 10:30 PM"),
        ("Jio-bp Reliance Mobility Station", "Reliance (Jio-bp)", 0.035, 0.021, "Open 24 Hours"),
    ]
    stations = []
    for name, comp, dlat, dlng, hrs in sample_offsets:
        if company_filter and company_filter.lower() not in comp.lower() and company_filter.lower() not in name.lower():
            continue
        slat = round(lat + dlat, 5)
        slng = round(lng + dlng, 5)
        dist = round(_haversine_km(lat, lng, slat, slng), 2)
        stations.append(
            {
                "name": name,
                "company": comp,
                "address": f"Approx. {dist:.1f} km from search center (Dev Mode placeholder)",
                "lat": slat,
                "lng": slng,
                "distance_km": dist,
                "operating_hours": hrs,
                "directions_url": f"https://www.google.com/maps/dir/?api=1&destination={slat},{slng}",
            }
        )

    return {
        "mode": "development_mode",
        "notice": (
            "Development Mode sample stations shown around search coordinates. "
            "Configure GOOGLE_MAPS_API_KEY for live Google Places station discovery."
        ),
        "search_center": {"lat": lat, "lng": lng},
        "stations": sorted(stations, key=lambda s: s["distance_km"]),
    }
