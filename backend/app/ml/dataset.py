
"""Historical landslide data preprocessing (ALGORITHM 3) and ML dataset preparation.

NASA Global Landslide Catalog (GLC) columns used:
event_date, latitude, longitude, landslide_trigger, landslide_category,
landslide_size, location_accuracy, country_name, admin_division_name,
event_id, event_title, source_name, fatality_count.

This module tolerates column-name case differences and missing accuracy values.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from app.gis.geo import NE_BBOX, haversine_km


RAIN_TRIGGERS = {
    "downpour",
    "rain",
    "continuous_rain",
    "monsoon",
    "tropical_cyclone",
    "flooding",
}


def _norm(c: str) -> str:
    return c.strip().lower().replace(" ", "_")


def clean_nasa_glc(
    df: pd.DataFrame,
    bbox=NE_BBOX,
    max_location_accuracy_km: float = 25.0,
) -> tuple[pd.DataFrame, dict]:
    """Clean raw GLC into NE-India rainfall-triggered events.

    Returns:
        clean_df: cleaned historical landslide records.
        report: counts of records removed at each filtering stage.
    """

    d = df.copy()
    d.columns = [_norm(c) for c in d.columns]

    rep = {"raw_rows": len(d)}

    # Required columns
    need = {"latitude", "longitude", "event_date"}

    if not need <= set(d.columns):
        raise ValueError(
            f"GLC file missing columns: {sorted(need - set(d.columns))}"
        )

    # Convert coordinates safely
    d["latitude"] = pd.to_numeric(d["latitude"], errors="coerce")
    d["longitude"] = pd.to_numeric(d["longitude"], errors="coerce")

    # Parse event dates
    d["event_date"] = pd.to_datetime(
        d["event_date"],
        errors="coerce",
        utc=True,
    )

    # Remove records without essential information
    n = len(d)

    d = d.dropna(
        subset=["latitude", "longitude", "event_date"]
    )

    rep["dropped_missing_core_fields"] = n - len(d)

    # Keep records inside Northeast India bounding box
    n = len(d)

    d = d[
        d["latitude"].between(bbox[0], bbox[1])
        & d["longitude"].between(bbox[2], bbox[3])
    ]

    rep["dropped_outside_ne_bbox"] = n - len(d)

    # Keep rainfall-triggered landslides
    if "landslide_trigger" in d.columns:
        n = len(d)

        trig = (
            d["landslide_trigger"]
            .fillna("")
            .astype(str)
            .str.strip()
            .str.lower()
            .str.replace(" ", "_", regex=False)
        )

        d = d[trig.isin(RAIN_TRIGGERS)]

        rep["dropped_non_rain_trigger"] = n - len(d)

    else:
        rep["warning"] = (
            "No landslide_trigger column - "
            "cannot restrict to rainfall-triggered events."
        )

    # Filter location accuracy.
    # Missing, unknown, and unsupported values are excluded.
    if "location_accuracy" in d.columns:

        def km(value):
            """Convert GLC location accuracy into kilometres."""

            if pd.isna(value):
                return np.nan

            s = str(value).strip().lower()

            if s == "exact":
                return 0.1

            digits = "".join(
                ch for ch in s
                if ch.isdigit() or ch == "."
            )

            if digits and "km" in s:
                try:
                    return float(digits)
                except ValueError:
                    return np.nan

            return np.nan

        acc = d["location_accuracy"].map(km)

        n = len(d)

        d = d[
            acc.reindex(d.index).le(max_location_accuracy_km)
        ]

        rep[
            "dropped_location_accuracy_over_%gkm_or_unknown"
            % max_location_accuracy_km
        ] = n - len(d)

    else:
        rep["warning_location_accuracy"] = (
            "No location_accuracy column - "
            "location accuracy filtering was not possible."
        )

    # Remove duplicate event records
    n = len(d)

    d = d.drop_duplicates(
        subset=["latitude", "longitude", "event_date"]
    )

    rep["dropped_duplicates"] = n - len(d)

    # Create date-only feature
    d["event_day"] = (
        d["event_date"]
        .dt.floor("D")
        .dt.tz_localize(None)
    )

    rep["clean_rows"] = len(d)

    if len(d):
        rep["date_range"] = [
            str(d["event_day"].min().date()),
            str(d["event_day"].max().date()),
        ]

    return d.reset_index(drop=True), rep


def sample_pseudo_absences(
    events: pd.DataFrame,
    n_per_event: int = 3,
    min_km: float = 10.0,
    min_days: int = 3,
    bbox=NE_BBOX,
    seed: int = 42,
) -> pd.DataFrame:
    """Generate background location-days.

    These are pseudo-absence samples, NOT confirmed non-landslide events.
    They are used as background examples for exploratory model training.
    """

    rng = np.random.default_rng(seed)

    if events.empty:
        return events.iloc[0:0]

    lat_lo = max(
        bbox[0],
        events["latitude"].min() - 0.3,
    )

    lat_hi = min(
        bbox[1],
        events["latitude"].max() + 0.3,
    )

    lon_lo = max(
        bbox[2],
        events["longitude"].min() - 0.3,
    )

    lon_hi = min(
        bbox[3],
        events["longitude"].max() + 0.3,
    )

    d0 = events["event_day"].min()
    d1 = events["event_day"].max()

    span = max(1, (d1 - d0).days)

    out = []
    tries = 0

    target = n_per_event * len(events)

    ev_lat = events["latitude"].to_numpy()
    ev_lon = events["longitude"].to_numpy()

    ev_day = events["event_day"].to_numpy("datetime64[D]")

    while len(out) < target and tries < target * 50:

        tries += 1

        lat = rng.uniform(lat_lo, lat_hi)
        lon = rng.uniform(lon_lo, lon_hi)

        day = d0 + pd.Timedelta(
            days=int(rng.integers(0, span + 1))
        )

        close = False

        dd = np.abs(
            (
                ev_day
                - np.datetime64(day.date(), "D")
            ).astype(int)
        )

        nearby_indices = np.where(dd <= min_days)[0]

        for i in nearby_indices:

            distance = haversine_km(
                lat,
                lon,
                ev_lat[i],
                ev_lon[i],
            )

            if distance < min_km:
                close = True
                break

        if not close:
            out.append(
                {
                    "latitude": lat,
                    "longitude": lon,
                    "event_day": day,
                    "label": 0,
                }
            )

    return pd.DataFrame(out)


def build_labelled_frame(
    events: pd.DataFrame,
    absences: pd.DataFrame,
) -> pd.DataFrame:
    """Combine reported events and background pseudo-absence samples."""

    pos = events[
        ["latitude", "longitude", "event_day"]
    ].copy()

    pos["label"] = 1

    negative = absences[
        ["latitude", "longitude", "event_day", "label"]
    ].copy()

    return pd.concat(
        [pos, negative],
        ignore_index=True,
    )


def add_prior_event_counts(
    frame: pd.DataFrame,
    events: pd.DataFrame,
    radius_km: float = 25.0,
) -> pd.DataFrame:
    """Count previously reported events within a specified radius.

    Only events strictly before the sample date are counted.
    The current event and future events are never included.
    """

    f = frame.copy()

    ev_lat = events["latitude"].to_numpy()
    ev_lon = events["longitude"].to_numpy()

    ev_day = events["event_day"].to_numpy("datetime64[D]")

    counts = []

    for lat, lon, day in zip(
        f["latitude"],
        f["longitude"],
        f["event_day"],
    ):

        sample_day = np.datetime64(
            pd.Timestamp(day).date(),
            "D",
        )

        prior_indices = np.where(
            ev_day < sample_day
        )[0]

        count = 0

        for i in prior_indices:

            distance = haversine_km(
                lat,
                lon,
                ev_lat[i],
                ev_lon[i],
            )

            if distance <= radius_km:
                count += 1

        counts.append(count)

    f["hist_events_25km"] = counts

    return f
