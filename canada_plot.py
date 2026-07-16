import json
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen
import pandas as pd

from config import PROVINCES

label_lats = {
    "British Columbia": 54.5,
    "Alberta": 54.0,
    "Saskatchewan": 53.5,
    "Manitoba": 54.0,
    "Ontario": 51,
    "Quebec": 51.5,
    "New Brunswick": 46.5,
    "Nova Scotia": 44.0,
    "Prince Edward Island": 46.8,
    "Newfoundland and Labrador": 48.5,
    "Yukon": 63,
    "Northwest Territories": 64,
    "Nunavut": 65,
}

label_lons = {
    "British Columbia": -125.0,
    "Alberta": -114.5,
    "Saskatchewan": -106.5,
    "Manitoba": -97.0,
    "Ontario": -86.0,
    "Quebec": -71.5,
    "New Brunswick": -66.5,
    "Nova Scotia": -61.8,
    "Prince Edward Island": -63.0,
    "Newfoundland and Labrador": -56.5,
    "Yukon": -136.0,
    "Northwest Territories": -119.0,
    "Nunavut": -97,
}

def _load_canada_province_geojson(data_dir: Path) -> dict:
    def canonical_province_name(raw: str | None) -> str | None:
        if raw is None:
            return None
        aliases = {
            "newfoundland and labrador": "Newfoundland and Labrador",
            "newfoundland & labrador": "Newfoundland and Labrador",
            "prince edward island": "Prince Edward Island",
            "nova scotia": "Nova Scotia",
            "new brunswick": "New Brunswick",
            "quebec": "Quebec",
            "quebec province": "Quebec",
            "québec": "Quebec",
            "ontario": "Ontario",
            "manitoba": "Manitoba",
            "saskatchewan": "Saskatchewan",
            "alberta": "Alberta",
            "british columbia": "British Columbia",
            "yukon territory": "Yukon",
            "northwest territories": "Northwest Territories",
            "nunavut": "Nunavut",
        }
        normalized = " ".join(str(raw).strip().lower().split())
        return aliases.get(normalized)

    def normalize_geojson(candidate: dict) -> dict:
        if not isinstance(candidate, dict):
            raise ValueError("GeoJSON payload is not a JSON object.")
        features = candidate.get("features")
        if not isinstance(features, list) or not features:
            raise ValueError("GeoJSON has no features.")

        property_keys = [
            "name",
            "name_en",
            "shapeName",
            "shapeGroup",
            "PRENAME",
            "NAME_1",
            "province",
        ]

        normalized_features = []
        for feature in features:
            if not isinstance(feature, dict):
                continue
            properties = feature.get("properties", {})
            if not isinstance(properties, dict):
                properties = {}

            raw_name = None
            for key in property_keys:
                if key in properties and properties[key]:
                    raw_name = str(properties[key])
                    break

            canonical = canonical_province_name(raw_name)
            geometry = feature.get("geometry")
            if canonical in PROVINCES and geometry:
                normalized_features.append(
                    {
                        "type": "Feature",
                        "properties": {"name": canonical},
                        "geometry": geometry,
                    }
                )

        if not normalized_features:
            raise ValueError("GeoJSON did not contain recognizable Canadian provinces/territories.")

        return {"type": "FeatureCollection", "features": normalized_features}

    geo_dir = data_dir / "geography"
    geo_path = geo_dir / "canada_provinces.geojson"

    if geo_path.exists():
        cached = json.loads(geo_path.read_text(encoding="utf-8"))
        return normalize_geojson(cached)

    # Prefer a higher-quality ADM1 source, then fallback to click_that_hood.
    geojson_urls = [
        # "https://raw.githubusercontent.com/wmgeolab/geoBoundaries/main/releaseData/gbOpen/CAN/ADM1/geoBoundaries-CAN-ADM1.geojson",
        "https://raw.githubusercontent.com/codeforgermany/click_that_hood/main/public/data/canada.geojson",
    ]
    errors: list[str] = []
    for geojson_url in geojson_urls:
        try:
            with urlopen(geojson_url, timeout=20) as response:
                payload = response.read().decode("utf-8")
            normalized = normalize_geojson(json.loads(payload))

            geo_dir.mkdir(parents=True, exist_ok=True)
            geo_path.write_text(json.dumps(normalized), encoding="utf-8")
            return normalized
        except (URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
            errors.append(f"{geojson_url}: {exc}")

    raise RuntimeError(
        "Failed to load Canada province boundaries from all configured sources. "
        f"Details: {'; '.join(errors)}"
    )


def plot_metric_on_canada_map(
    provincial_df: pd.DataFrame,
    metric_col: str,
    output_path: Path,
    data_dir: Path,
    title: str | None = None,
    width: int = 1000,
    height: int = 600,
) -> Path | None:
    required_cols = {"province", metric_col}
    if not required_cols.issubset(provincial_df.columns):
        missing = sorted(required_cols - set(provincial_df.columns))
        raise ValueError(f"Missing required columns for mapping: {missing}")

    try:
        import plotly.express as px
    except ImportError:
        print("Skipping map plot: install 'plotly' to enable map output.")
        return None

    try:
        geojson = _load_canada_province_geojson(data_dir=data_dir)
    except Exception as exc:
        print(f"Skipping map plot: could not load Canada province boundaries ({exc}).")
        return None

    map_df = provincial_df[["province", metric_col]].copy()
    map_df[metric_col] = pd.to_numeric(map_df[metric_col], errors="coerce").fillna(0.0)

    fig = px.choropleth(
        map_df,
        geojson=geojson,
        locations="province",
        featureidkey="properties.name",
        color=metric_col,
        color_continuous_scale="RdBu",
        color_continuous_midpoint=0.0,
        labels={metric_col: metric_col.replace("_", " ")},
        title=title or f"{metric_col.replace('_', ' ').title()} by Province",
    )
    fig.update_coloraxes(showscale=False)

    def iter_lon_lat_pairs(coords: object):
        if not isinstance(coords, list):
            return
        if len(coords) == 2 and all(isinstance(v, (int, float)) for v in coords):
            yield float(coords[0]), float(coords[1])
            return
        for item in coords:
            yield from iter_lon_lat_pairs(item)

    def feature_centroid(feature: dict) -> tuple[float, float] | None:
        geometry = feature.get("geometry", {}) if isinstance(feature, dict) else {}
        coords = geometry.get("coordinates") if isinstance(geometry, dict) else None
        if coords is None:
            return None

        points = list(iter_lon_lat_pairs(coords))
        if not points:
            return None

        lon = sum(point[0] for point in points) / len(points)
        lat = sum(point[1] for point in points) / len(points)
        return lon, lat

    centroid_rows: list[dict[str, object]] = []
    for feature in geojson.get("features", []):
        if not isinstance(feature, dict):
            continue
        province = feature.get("properties", {}).get("name")
        centroid = feature_centroid(feature)
        if province in PROVINCES and centroid is not None:
            centroid_rows.append(
                {"province": province, "lon": centroid[0], "lat": centroid[1]}
            )

    centroid_df = pd.DataFrame(centroid_rows)
    if not centroid_df.empty:
        label_df = map_df.merge(centroid_df, on="province", how="left")
    else:
        label_df = map_df.copy()
        label_df["lon"] = pd.NA
        label_df["lat"] = pd.NA

    label_df["lon"] = label_df["province"].map(label_lons).combine_first(label_df["lon"])
    label_df["lat"] = label_df["province"].map(label_lats).combine_first(label_df["lat"])
    label_df = label_df.dropna(subset=["lon", "lat"])

    value_abs_max = label_df[metric_col].abs().max() if not label_df.empty else 0
    if value_abs_max >= 1000:
        label_df["label_text"] = label_df[metric_col].map(lambda value: f"{value:,.0f}")
    else:
        label_df["label_text"] = label_df[metric_col].map(lambda value: f"{value:,.2f}")

    fig.add_scattergeo(
        lon=label_df["lon"],
        lat=label_df["lat"],
        text=label_df["label_text"],
        mode="text",
        showlegend=False,
        hoverinfo="none",
        textfont={"size": 12, "color": "black", "shadow": "auto"},
    )

    fig.update_geos(
        visible=False,
        projection=dict(type="conic conformal",
                    parallels=[49, 77],
                    rotation=dict(lon=-95)
                        ),
        center={"lat": 62, "lon": -96},
        lataxis_range=[41, 83],
        lonaxis_range=[-142, -52],
    )
    fig.update_layout(
        autosize=False,
        width=width,
        height=height,
        margin={"r": 8, "t": 28, "l": 8, "b": 8},
        title={
            "y": 0.99,
            "x": 0.5,
            "xanchor": "center",
            "yanchor": "top",
            "pad": {"t": 0, "b": 0},
        },
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.suffix.lower() == ".html":
        fig.write_html(str(output_path), include_plotlyjs="cdn")
    else:
        fig.write_image(str(output_path))
    return output_path

