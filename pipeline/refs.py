"""Place references, shared by overrides.json and llm_extractions.json.

A reference is one of
  "Name"                    resolved through the gazetteer (Latin or Japanese name)
  "Name, Prefecture"        same, restricted to a prefecture ("Nara, Nara" = the city)
  "gn:1854345"              an exact GeoNames id from the catalog
  {"name", "lat", "lon", "kind"?, "prefecture"?}   a custom place, id `custom:<slug>`
  {..., "nameJa"?, "lookup": true}   (LLM output) use the GeoNames place with this name if one lies
                                     within LOOKUP_MAX_KM of lat/lon, else the custom place
"""
import math

from common import slugify

LOOKUP_MAX_KM = 15


def distance_km(a_lat, a_lon, b_lat, b_lon):
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def _lookup_near(ref, gaz):
    """GeoNames place named like the ref (Latin or Japanese) close to its coordinates, or None."""
    for name in (ref.get("nameJa"), ref["name"]):
        if not name:
            continue
        for pref in (ref.get("prefecture"), None):
            place = gaz.lookup(name, pref) if pref else gaz.lookup(name)
            if place and distance_km(place.lat, place.lon, ref["lat"], ref["lon"]) <= LOOKUP_MAX_KM:
                return place
    return None

KINDS = {"spot", "city", "town", "village", "island", "area", "prefecture", "region"}


class RefError(ValueError):
    pass


def resolve_ref(ref, gaz):
    """Return the gazetteer Place for a reference (registering custom places). Raises RefError."""
    if isinstance(ref, dict):
        missing = [k for k in ("name", "lat", "lon") if k not in ref]
        if missing:
            raise RefError("custom place %r is missing %s" % (ref, ", ".join(missing)))
        kind = ref.get("kind", "spot")
        if kind not in KINDS:
            raise RefError("custom place %r: unknown kind %r" % (ref["name"], kind))
        if ref.get("lookup"):
            near = _lookup_near(ref, gaz)
            if near is not None:
                # GeoNames romanizations are clunky ("Hasami Cho"); first LLM name wins, the id stays the same.
                near.display = near.display or ref["name"]
                return near
        try:
            return gaz.add_custom("custom:" + slugify(ref["name"]), ref["name"], ref["lat"], ref["lon"],
                                  kind, ref.get("prefecture"))
        except ValueError as e:
            raise RefError(str(e))
    if not isinstance(ref, str) or not ref.strip():
        raise RefError("bad place reference %r" % (ref,))
    ref = ref.strip()
    if ref.startswith(("gn:", "custom:")):
        if ref not in gaz.places:
            raise RefError("unknown place id %r" % ref)
        return gaz.places[ref]
    name, _, pref = ref.rpartition(",") if "," in ref else (ref, "", "")
    name, pref = name.strip(), pref.strip()
    if not name:
        name, pref = pref, ""
    place = gaz.lookup(name, pref or None)
    if place is None:
        raise RefError("no place found for reference %r" % ref)
    return place


def ref_for(place, gaz):
    """The most readable reference that resolves back to this place."""
    if place.id.startswith("custom:"):
        return {"name": place.name, "lat": place.lat, "lon": place.lon, "kind": place.kind}
    ref = place.name if not place.prefecture or place.kind == "prefecture" else "%s, %s" % (place.name, place.prefecture)
    try:
        if resolve_ref(ref, gaz).id == place.id:
            return ref
    except RefError:
        pass
    return place.id
