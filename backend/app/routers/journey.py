"""Journey Feasibility ('Can I Reach My Destination?'), Round-Trip, Multi-Route Optimization & Stations."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models import RoutePrediction, User, UserVehicle, VehicleModel
from ..schemas import JourneyRequirementsRequest, RouteOptimizeRequest
from ..security import get_current_user
from ..services.maps_service import (
    autocomplete_places,
    calculate_road_distance,
    fetch_route_candidates,
    find_fuel_stations,
)
from ..services.vehicle_intelligence import (
    get_fuel_unit,
    get_predictor,
    refresh_vehicle_mileage_profile,
)

router = APIRouter(tags=["Journey, Routes & Fuel Stations"])


def _get_vehicle(db: Session, vehicle_id: int, user_id: int) -> UserVehicle:
    v = (
        db.query(UserVehicle)
        .options(joinedload(UserVehicle.model).joinedload(VehicleModel.category))
        .filter(UserVehicle.id == vehicle_id, UserVehicle.user_id == user_id)
        .first()
    )
    if not v:
        raise HTTPException(status_code=404, detail="Vehicle not found.")
    return v


async def _evaluate_journey(
    payload: JourneyRequirementsRequest,
    db: Session,
    current_user: User,
    force_round_trip: Optional[bool] = None,
):
    vehicle = _get_vehicle(db, payload.user_vehicle_id, current_user.id)
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    predictor = get_predictor()

    is_round_trip = payload.is_round_trip if force_round_trip is None else force_round_trip

    # Resolve distance via Google Routes / Dev Mode if user didn't pass distance_km manually
    route_meta = await fetch_route_candidates(payload.origin_name, payload.destination_name)
    one_way_km = payload.distance_km
    if one_way_km is None:
        one_way_km = route_meta["candidates"][0]["distance_km"]
    total_distance_km = round(one_way_km * (2.0 if is_round_trip else 1.0), 2)

    speed = payload.expected_speed_kmh or vehicle.model.optimal_speed_kmh
    traffic_res = predictor.predict_traffic_consumption(
        category_code=vehicle.model.category.code,
        fuel_type=vehicle.model.fuel_type,
        engine_capacity_cc=vehicle.model.engine_capacity_cc,
        claimed_mileage=vehicle.model.claimed_mileage,
        optimal_speed_kmh=vehicle.model.optimal_speed_kmh,
        vehicle_age_years=profile["health"]["age_years"],
        health_score=profile["health"]["health_score"],
        speed_kmh=speed,
        traffic_level=payload.traffic_level,
        road_type="mixed",
        personalized_base_mileage=profile["predicted_mileage"],
    )

    eff_mileage = traffic_res["effective_mileage"]
    fuel_unit = get_fuel_unit(vehicle.model.fuel_type)
    avail = (
        payload.available_fuel_qty
        if payload.available_fuel_qty is not None
        else (vehicle.available_fuel_qty if vehicle.available_fuel_qty is not None else 0.0)
    )

    one_way_fuel = round(one_way_km / eff_mileage, 2)
    return_fuel = one_way_fuel if is_round_trip else 0.0
    total_fuel_required = round(total_distance_km / eff_mileage, 2)
    safety_reserve_qty = round(total_fuel_required * (payload.safety_reserve_pct / 100.0), 2)
    fuel_needed_with_reserve = round(total_fuel_required + safety_reserve_qty, 2)

    available_range_km = round(avail * eff_mileage, 1)
    remaining_after = round(avail - total_fuel_required, 2)
    additional_fuel_no_reserve = round(max(0.0, total_fuel_required - avail), 2)
    additional_fuel_with_reserve = round(max(0.0, fuel_needed_with_reserve - avail), 2)

    if avail >= fuel_needed_with_reserve:
        status_code = "SUFFICIENT_FUEL"
        status_title = "SUFFICIENT FUEL"
        status_msg = (
            f"Estimated fuel ({avail:.2f} {fuel_unit}) covers the {total_distance_km:.1f} km journey "
            f"including your {payload.safety_reserve_pct:.0f}% safety reserve ({safety_reserve_qty:.2f} {fuel_unit})."
        )
    elif avail >= total_fuel_required:
        status_code = "REFUEL_RECOMMENDED"
        status_title = "REFUEL RECOMMENDED"
        status_msg = (
            f"Journey may be possible, but remaining fuel ({remaining_after:.2f} {fuel_unit}) is below your "
            f"{payload.safety_reserve_pct:.0f}% safety reserve ({safety_reserve_qty:.2f} {fuel_unit}). "
            f"Consider adding ~{additional_fuel_with_reserve:.2f} {fuel_unit}."
        )
    else:
        status_code = "INSUFFICIENT_FUEL"
        status_title = "INSUFFICIENT FUEL"
        status_msg = (
            f"Available fuel ({avail:.2f} {fuel_unit}) is insufficient for {total_distance_km:.1f} km. "
            f"You need approximately {additional_fuel_no_reserve:.2f} {fuel_unit} more "
            f"({additional_fuel_with_reserve:.2f} {fuel_unit} including safety reserve)."
        )

    est_cost = (
        round(total_fuel_required * payload.fuel_price_per_unit, 2)
        if payload.fuel_price_per_unit is not None
        else None
    )
    additional_cost = (
        round(additional_fuel_with_reserve * payload.fuel_price_per_unit, 2)
        if payload.fuel_price_per_unit is not None
        else None
    )

    stations_along = []
    if status_code in {"INSUFFICIENT_FUEL", "REFUEL_RECOMMENDED"}:
        mid_lat = (route_meta["origin"]["lat"] + route_meta["destination"]["lat"]) / 2.0
        mid_lng = (route_meta["origin"]["lng"] + route_meta["destination"]["lng"]) / 2.0
        st_res = await find_fuel_stations(lat=mid_lat, lng=mid_lng)
        stations_along = st_res["stations"]

    db.commit()
    return {
        "origin_name": payload.origin_name,
        "destination_name": payload.destination_name,
        "is_round_trip": is_round_trip,
        "one_way_distance_km": one_way_km,
        "total_distance_km": total_distance_km,
        "vehicle_name": f"{vehicle.model.manufacturer} {vehicle.model.model_name}",
        "fuel_type": vehicle.model.fuel_type,
        "fuel_unit": fuel_unit,
        "estimated_mileage": eff_mileage,
        "mileage_unit": vehicle.model.mileage_unit,
        "prediction_source": profile["prediction_source"],
        "available_fuel": avail,
        "available_range_km": available_range_km,
        "one_way_fuel_required": one_way_fuel,
        "return_fuel_required": return_fuel,
        "fuel_required": total_fuel_required,
        "safety_reserve_pct": payload.safety_reserve_pct,
        "safety_reserve_qty": safety_reserve_qty,
        "remaining_fuel": round(max(0.0, remaining_after), 2),
        "additional_fuel_required": additional_fuel_no_reserve,
        "additional_fuel_with_reserve": additional_fuel_with_reserve,
        "estimated_fuel_cost": est_cost,
        "additional_cost_with_reserve": additional_cost,
        "feasibility_status": status_code,
        "feasibility_title": status_title,
        "feasibility_message": status_msg,
        "safety_disclaimer": (
            "Estimates depend on traffic, speed, load, and vehicle condition and cannot guarantee "
            "arrival without refuelling. Maintain a fuel reserve to protect fuel pumps and handle detours."
        ),
        "intermediate_stations": stations_along,
        "map_mode": route_meta["mode"],
    }


@router.post("/journey/requirements")
async def journey_requirements(
    payload: JourneyRequirementsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _evaluate_journey(payload, db, current_user)


@router.post("/journey/feasibility")
async def journey_feasibility(
    payload: JourneyRequirementsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _evaluate_journey(payload, db, current_user)


@router.post("/journey/round-trip")
async def journey_round_trip(
    payload: JourneyRequirementsRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _evaluate_journey(payload, db, current_user, force_round_trip=True)


async def _compute_three_routes(
    payload: RouteOptimizeRequest,
    db: Session,
    current_user: User,
):
    vehicle = _get_vehicle(db, payload.user_vehicle_id, current_user.id)
    profile = refresh_vehicle_mileage_profile(db, vehicle)
    predictor = get_predictor()

    route_bundle = await fetch_route_candidates(
        origin_name=payload.origin_name,
        destination_name=payload.destination_name,
        origin_lat=payload.origin_lat,
        origin_lng=payload.origin_lng,
        destination_lat=payload.destination_lat,
        destination_lng=payload.destination_lng,
    )

    avail = (
        payload.available_fuel_qty
        if payload.available_fuel_qty is not None
        else (vehicle.available_fuel_qty if vehicle.available_fuel_qty is not None else 0.0)
    )
    fuel_unit = get_fuel_unit(vehicle.model.fuel_type)

    scored = []
    for cand in route_bundle["candidates"]:
        pred = predictor.predict_traffic_consumption(
            category_code=vehicle.model.category.code,
            fuel_type=vehicle.model.fuel_type,
            engine_capacity_cc=vehicle.model.engine_capacity_cc,
            claimed_mileage=vehicle.model.claimed_mileage,
            optimal_speed_kmh=vehicle.model.optimal_speed_kmh,
            vehicle_age_years=profile["health"]["age_years"],
            health_score=profile["health"]["health_score"],
            speed_kmh=cand["avg_speed_kmh"],
            traffic_level=cand["traffic_condition"],
            road_type=cand["road_type"],
            road_gradient=cand["road_gradient"],
            personalized_base_mileage=profile["predicted_mileage"],
        )
        eff_mileage = pred["effective_mileage"]
        fuel_consumed = round(cand["distance_km"] / eff_mileage, 2)
        est_cost = (
            round(fuel_consumed * payload.fuel_price_per_unit, 2)
            if payload.fuel_price_per_unit is not None
            else None
        )
        rem_fuel = round(avail - fuel_consumed, 2)
        # Balanced score normalizes time + fuel
        balanced_score = (cand["duration_minutes"] / 60.0) * 0.5 + fuel_consumed * 0.5
        scored.append(
            {
                **cand,
                "predicted_mileage": eff_mileage,
                "estimated_fuel_consumed": fuel_consumed,
                "estimated_cost": est_cost,
                "remaining_fuel": rem_fuel,
                "balanced_score": balanced_score,
            }
        )

    # Assign Route A (Fastest), Route B (Fuel Saver), Route C (Balanced)
    fastest = min(scored, key=lambda r: r["duration_minutes"])
    remaining_for_fuel = [r for r in scored if r is not fastest] or scored
    fuel_saver = min(remaining_for_fuel, key=lambda r: r["estimated_fuel_consumed"])
    remaining_for_bal = [r for r in scored if r not in (fastest, fuel_saver)] or scored
    balanced = min(remaining_for_bal, key=lambda r: r["balanced_score"])

    # Ensure true fuel-saver label reflects lowest fuel if fastest happened to also be lowest fuel
    true_lowest_fuel = min(scored, key=lambda r: r["estimated_fuel_consumed"])
    if true_lowest_fuel is fastest and len(scored) > 1:
        fuel_saver = true_lowest_fuel
        others = [r for r in scored if r is not fuel_saver]
        fastest = min(others, key=lambda r: r["duration_minutes"]) if others else fuel_saver

    tagged = [
        {
            "route_id": "route_a",
            "route_label": "Route A – Fastest Route",
            "route_key": "fastest",
            "summary": fastest["summary"],
            "distance_km": fastest["distance_km"],
            "duration_minutes": fastest["duration_minutes"],
            "avg_speed_kmh": fastest["avg_speed_kmh"],
            "traffic_condition": fastest["traffic_condition"],
            "road_type": fastest["road_type"],
            "predicted_mileage": fastest["predicted_mileage"],
            "estimated_fuel_consumed": fastest["estimated_fuel_consumed"],
            "fuel_unit": fuel_unit,
            "estimated_cost": fastest["estimated_cost"],
            "remaining_fuel": fastest["remaining_fuel"],
            "polyline": fastest["polyline"],
            "explanation": (
                f"Lowest travel time ({fastest['duration_minutes']:.0f} min) with "
                f"{fastest['traffic_condition']} traffic at ~{fastest['avg_speed_kmh']:.0f} km/h."
            ),
        },
        {
            "route_id": "route_b",
            "route_label": "Route B – Fuel Saver Route",
            "route_key": "fuel_saver",
            "summary": fuel_saver["summary"],
            "distance_km": fuel_saver["distance_km"],
            "duration_minutes": fuel_saver["duration_minutes"],
            "avg_speed_kmh": fuel_saver["avg_speed_kmh"],
            "traffic_condition": fuel_saver["traffic_condition"],
            "road_type": fuel_saver["road_type"],
            "predicted_mileage": fuel_saver["predicted_mileage"],
            "estimated_fuel_consumed": fuel_saver["estimated_fuel_consumed"],
            "fuel_unit": fuel_unit,
            "estimated_cost": fuel_saver["estimated_cost"],
            "remaining_fuel": fuel_saver["remaining_fuel"],
            "polyline": fuel_saver["polyline"],
            "explanation": (
                f"Lowest predicted fuel consumption ({fuel_saver['estimated_fuel_consumed']:.2f} {fuel_unit}) "
                f"due to smoother {fuel_saver['traffic_condition']} traffic and steady cruising speed "
                f"even if not the shortest distance."
            ),
        },
        {
            "route_id": "route_c",
            "route_label": "Route C – Balanced Route",
            "route_key": "balanced",
            "summary": balanced["summary"],
            "distance_km": balanced["distance_km"],
            "duration_minutes": balanced["duration_minutes"],
            "avg_speed_kmh": balanced["avg_speed_kmh"],
            "traffic_condition": balanced["traffic_condition"],
            "road_type": balanced["road_type"],
            "predicted_mileage": balanced["predicted_mileage"],
            "estimated_fuel_consumed": balanced["estimated_fuel_consumed"],
            "fuel_unit": fuel_unit,
            "estimated_cost": balanced["estimated_cost"],
            "remaining_fuel": balanced["remaining_fuel"],
            "polyline": balanced["polyline"],
            "explanation": (
                "Balances travel duration, traffic delays, and fuel expenditure for everyday commuting."
            ),
        },
    ]

    for rt in tagged:
        db.add(
            RoutePrediction(
                user_vehicle_id=vehicle.id,
                route_label=rt["route_key"],
                route_summary=rt["summary"],
                distance_km=rt["distance_km"],
                duration_minutes=rt["duration_minutes"],
                traffic_condition=rt["traffic_condition"],
                traffic_data_source=(
                    "google_routes_live" if route_bundle["is_live_traffic"] else "development_mode_estimate"
                ),
                estimated_fuel_consumed=rt["estimated_fuel_consumed"],
                estimated_cost=rt["estimated_cost"],
                remaining_fuel_after=rt["remaining_fuel"],
                polyline_encoded=rt["polyline"],
                explanation=rt["explanation"],
            )
        )
    db.commit()

    return {
        "mode": route_bundle["mode"],
        "is_live_traffic": route_bundle["is_live_traffic"],
        "notice": route_bundle.get("notice"),
        "origin": route_bundle["origin"],
        "destination": route_bundle["destination"],
        "vehicle_name": f"{vehicle.model.manufacturer} {vehicle.model.model_name}",
        "fuel_unit": fuel_unit,
        "recommended_preference": payload.preference,
        "routes": tagged,
    }


@router.post("/routes/alternatives")
async def route_alternatives(
    payload: RouteOptimizeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _compute_three_routes(payload, db, current_user)


@router.post("/routes/optimize")
async def route_optimize(
    payload: RouteOptimizeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return await _compute_three_routes(payload, db, current_user)


@router.get("/locations/autocomplete")
async def location_autocomplete(q: str = Query(default="", max_length=120)):
    return await autocomplete_places(q)


@router.get("/routes/distance")
async def route_distance(
    origin: str = Query(..., min_length=2),
    destination: str = Query(..., min_length=2),
    origin_lat: Optional[float] = Query(default=None),
    origin_lng: Optional[float] = Query(default=None),
    destination_lat: Optional[float] = Query(default=None),
    destination_lng: Optional[float] = Query(default=None),
):
    return await calculate_road_distance(
        origin_name=origin,
        destination_name=destination,
        origin_lat=origin_lat,
        origin_lng=origin_lng,
        destination_lat=destination_lat,
        destination_lng=destination_lng,
    )


@router.get("/stations/nearby")
async def stations_nearby(
    lat: Optional[float] = Query(default=None),
    lng: Optional[float] = Query(default=None),
    location: Optional[str] = Query(default=None),
    company: Optional[str] = Query(default=None),
    radius_m: int = Query(default=8000, ge=500, le=50000),
):
    return await find_fuel_stations(
        lat=lat,
        lng=lng,
        query_location=location,
        company_filter=company,
        radius_m=radius_m,
    )


@router.get("/stations/along-route")
async def stations_along_route(
    origin: str = Query(...),
    destination: str = Query(...),
    company: Optional[str] = Query(default=None),
):
    route_bundle = await fetch_route_candidates(origin, destination)
    mid_lat = (route_bundle["origin"]["lat"] + route_bundle["destination"]["lat"]) / 2.0
    mid_lng = (route_bundle["origin"]["lng"] + route_bundle["destination"]["lng"]) / 2.0
    res = await find_fuel_stations(lat=mid_lat, lng=mid_lng, company_filter=company, radius_m=15000)
    res["route_origin"] = route_bundle["origin"]
    res["route_destination"] = route_bundle["destination"]
    return res
