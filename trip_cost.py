"""Shared trip economics. Distances are round trips; prices are euros/liter."""
from decimal import Decimal, ROUND_HALF_UP


def calculate_cost(liters, consumption, target_price, reference_price, round_trip_km, reference_round_trip_km=0):
    values = [Decimal(str(v)) for v in (liters, consumption, target_price, reference_price, round_trip_km, reference_round_trip_km)]
    if any(not v.is_finite() or v < 0 for v in values) or any(v == 0 for v in values[:4]):
        raise ValueError('Expected finite positive quantities/prices and nonnegative distances')
    liters, consumption, price, reference, km, reference_km = values
    rounded = lambda value, places: float(value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP))
    money = lambda value: rounded(value, 2)
    trip_liters = km/100*consumption
    extra = max(Decimal(0), km-reference_km)
    detour = extra/100*consumption*reference
    saving = liters*(reference-price)
    return {'pump_cost': money(liters*price), 'trip_fuel_liters': rounded(trip_liters, 4),
            'trip_cost': money(trip_liters*reference), 'extra_route_distance_km': rounded(extra, 3),
            'detour_cost': money(detour), 'pump_saving': money(saving), 'net_saving': money(saving-detour),
            'break_even_liters': rounded(detour/(reference-price), 2) if reference > price else None,
            'total_cost': money(liters*price+trip_liters*reference)}
