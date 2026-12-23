"""Functions to evaluate open building footprint databases against a normalized digital surface model (nDSM).

The notebooks in `notebooks/en` and `notebooks/es` explain every step and call these functions. Nothing here depends
on Mexico City: the place, the files and the parameters come from `config.py`.

Sections
    1. Coordinate systems and study area
    2. Reading the footprint databases (OpenStreetMap, Microsoft, Google, Overture, GlobalBuildingAtlas)
    3. Elevation models: tile pairing, virtual mosaic, boundary check between tiles
    4. Mask of buildable land
    5. Area evaluation (pixel counts)
    6. Object evaluation (reference objects, pairing rule, IoU, hexagons)
"""
import gzip
import json
import math
import os
import subprocess
import sys
from pathlib import Path

# With conda, GDAL and PROJ may not find their data files when the environment is not activated (common on Windows).
for _var, _sub in (("GDAL_DATA", "gdal"), ("PROJ_DATA", "proj")):
    for _base in (Path(sys.prefix) / "Library" / "share", Path(sys.prefix) / "share"):
        if (_base / _sub).exists():
            os.environ.setdefault(_var, str(_base / _sub))
            break

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from pyproj import CRS, Transformer
from rasterio.features import rasterize
from rasterio.windows import Window, from_bounds
from scipy import ndimage
from shapely.geometry import Polygon, box, shape

try:
    import orjson as _json            # faster; optional
    _loads = _json.loads
except ImportError:
    _loads = json.loads


# ==================================================================================================== 1. CRS and area
def utm_epsg(lon, lat):
    """EPSG code of the WGS 84 / UTM zone that contains a point given in longitude and latitude."""
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + zone


def resolve_crs(work_crs, area_path):
    """Return the metric CRS of the project. "auto" = UTM zone of the centre of the study area."""
    if work_crs != "auto":
        return CRS.from_user_input(work_crs).to_string()
    c = gpd.read_file(area_path).to_crs(4326).union_all().centroid
    return f"EPSG:{utm_epsg(c.x, c.y)}"


def read_districts(path, field, order, crs):
    """Study area as districts with a name (`district`) and a number 1..n (`k`). Without `field`, a single unit."""
    g = gpd.read_file(path).to_crs(crs)
    if field is None:
        g = gpd.GeoDataFrame({"district": ["study area"]}, geometry=[g.union_all()], crs=crs)
    else:
        if order:
            g = g.sort_values(order)
        g = g.reset_index(drop=True).rename(columns={field: "district"})
    g["k"] = np.arange(1, len(g) + 1)
    return g[["district", "k", "geometry"]]


def keep_inside(gdf, districts, crs):
    """Common rule for every database: a footprint is kept WHOLE (never cut) when its interior point
    (representative_point) falls inside the study area. Adds the district and the area in m2 (metric CRS)."""
    gdf = gdf.reset_index(drop=True).to_crs(crs)
    gdf["geometry"] = gdf.geometry.make_valid()
    pt = gpd.GeoDataFrame(geometry=gdf.representative_point(), crs=crs)
    pt = gpd.sjoin(pt, districts[["district", "geometry"]], how="left", predicate="within")
    gdf["district"] = pt[~pt.index.duplicated()]["district"]
    gdf = gdf[gdf["district"].notna()].copy()
    gdf["area_m2"] = gdf.area
    return gdf.reset_index(drop=True)


def crs_shift_m(src_crs, dst_crs, bounds):
    """Largest displacement (m) of the four corners of `bounds` when going from src_crs to dst_crs.
    Zero (or below 1 mm) means that both systems give the same coordinates, so a label can be changed without
    resampling (for example ITRF2008 / UTM 14N and WGS 84 / UTM 14N)."""
    t = Transformer.from_crs(src_crs, dst_crs, always_xy=True)
    xs = [bounds[0], bounds[2], bounds[0], bounds[2]]
    ys = [bounds[1], bounds[1], bounds[3], bounds[3]]
    x2, y2 = t.transform(xs, ys)
    return float(max(math.hypot(a - b, c - d) for a, b, c, d in zip(x2, xs, y2, ys)))


# ==================================================================================================== 2. Databases
def _first_vertex(coords):
    """First (lon, lat) pair of a GeoJSON coordinate array (Polygon or MultiPolygon)."""
    while isinstance(coords[0], (list, tuple)):
        coords = coords[0]
    return coords[0], coords[1]


def read_geofabrik(folder, layer, area_lonlat):
    """One layer of the Geofabrik "free" shapefiles (e.g. buildings_a, landuse_a, water_a): every feature that
    touches the study area, without cutting geometries. Geofabrik data are in EPSG:4326."""
    shp = Path(folder) / f"gis_osm_{layer}_free_1.shp"
    g = gpd.read_file(shp, bbox=tuple(area_lonlat.buffer(0.01).bounds))
    if g.crs is None or g.crs.to_epsg() != 4326:
        raise ValueError(f"{shp.name}: unexpected CRS {g.crs}")
    return g[g.intersects(area_lonlat)]


def read_microsoft(folder, area_lonlat):
    """Microsoft Global ML Building Footprints. Although the files end in .csv.gz, every line is a GeoJSON feature
    (GeoJSONSeq) with `height` and `confidence` (-1 = no value). Fast filter by the first vertex, then exact test."""
    folder = Path(folder)
    files = sorted(folder.glob("*.geojsonl")) or sorted(folder.glob("*.csv.gz"))
    if not files:
        raise FileNotFoundError(f"no *.csv.gz or *.geojsonl files in {folder}")
    x0, y0, x1, y1 = area_lonlat.buffer(0.01).bounds
    parts = []
    for f in files:
        geoms, props = [], []
        with (gzip.open(f, "rb") if f.suffix == ".gz" else open(f, "rb")) as h:
            for line in h:
                d = _loads(line)
                lon, lat = _first_vertex(d["geometry"]["coordinates"])
                if x0 <= lon <= x1 and y0 <= lat <= y1:
                    geoms.append(shape(d["geometry"]))
                    props.append((d["properties"].get("height"), d["properties"].get("confidence")))
        g = gpd.GeoDataFrame(props, columns=["height", "confidence"], geometry=geoms, crs=4326)
        parts.append(g[g.intersects(area_lonlat)])
        print(f"  {f.name}: {len(parts[-1]):,} footprints in the study area", flush=True)
    return gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=4326)


def read_google(path, area_lonlat, chunksize=1_000_000):
    """Google Open Buildings v3 (CSV with WKT geometry), read in chunks without unzipping the whole file.
    Fast filter by the centroid columns, then exact test."""
    x0, y0, x1, y1 = area_lonlat.buffer(0.01).bounds
    parts = []
    for b in pd.read_csv(path, chunksize=chunksize, dtype={"full_plus_code": str}):
        b = b[b.longitude.between(x0, x1) & b.latitude.between(y0, y1)]
        if len(b):
            # index=b.index keeps every geometry aligned with its own row
            g = gpd.GeoDataFrame(b.drop(columns="geometry"),
                                 geometry=gpd.GeoSeries.from_wkt(b.geometry.values, index=b.index), crs=4326)
            parts.append(g[g.intersects(area_lonlat)])
    return gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=4326)


def download_overture(area_lonlat, release, out, margin_deg=0.005):
    """Overture Maps buildings (type building) for the rectangle of the study area, with the official
    `overturemaps` client and a FIXED release so that the download can be repeated."""
    x0, y0, x1, y1 = area_lonlat.bounds
    bbox = f"{x0 - margin_deg:.4f},{y0 - margin_deg:.4f},{x1 + margin_deg:.4f},{y1 + margin_deg:.4f}"
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "overturemaps", "download", f"--bbox={bbox}", "-f", "geoparquet",
           "--type=building", f"--release={release}", "-o", str(out)]
    print(" ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)


def overture_origin(sources):
    """Database from which the GEOMETRY of an Overture building comes: the record of `sources` without `property`
    (the other records only contribute attributes). Returned as a short group name."""
    if sources is None or len(sources) == 0:
        return "Other"
    s = list(sources)
    geo = [d for d in s if not d.get("property")] or s
    name = str(geo[0].get("dataset")).lower()
    for key, group in (("openstreetmap", "OpenStreetMap"), ("microsoft", "Microsoft"), ("google", "Google"),
                       ("esri", "Esri")):
        if key in name:
            return group
    return "Other"


GBA_ORIGIN = {"osm": "OpenStreetMap", "ms": "Microsoft", "google": "Google", "ours2": "GBA own (PlanetScope)"}


def read_gba(files, area_3857, margin_m=2000):
    """GlobalBuildingAtlas tile (GeoJSON in EPSG:3857, one feature per line; two licence parts). The 11 GB file is
    streamed: a line is kept when its first vertex falls in the rectangle of the study area plus `margin_m`."""
    x0, y0, x1, y1 = area_3857.buffer(margin_m).bounds
    tag_xy = b'"coordinates": [ [ [ '
    parts = []
    for part, path in files.items():
        feats = []
        with open(path, "rb", buffering=16 << 20) as f:
            for line in f:
                if b'"source": "' not in line:
                    continue                                  # header and closing lines of the FeatureCollection
                j = line.find(tag_xy) + len(tag_xy)
                while line[j:j + 1] in (b"[", b" "):          # MultiPolygon: one more level of brackets
                    j += 1
                k = line.find(b",", j)
                x, y = float(line[j:k]), float(line[k + 1: line.find(b"]", k)])
                if x0 <= x <= x1 and y0 <= y <= y1:
                    feats.append(_loads(line.rstrip().rstrip(b",")))
        g = gpd.GeoDataFrame.from_features(feats, crs=3857)
        g = g[g.intersects(area_3857)].copy()
        g.insert(0, "part", part)
        parts.append(g)
        print(f"  {Path(path).name}: {len(g):,} footprints in the study area", flush=True)
    return gpd.GeoDataFrame(pd.concat(parts, ignore_index=True), crs=3857)


def write_gpkg(gdf, path, layer="footprints"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    gdf.to_file(path, layer=layer, driver="GPKG")


# ==================================================================================================== 3. Elevation models
def pair_tiles(dsm_dir, dtm_dir, dsm_suffix, dtm_suffix, ext=".tif"):
    """Pairs DSM and DTM tiles by their key: <key><dsm_suffix>.tif with <key><dtm_suffix>.tif."""
    dsm = {p.stem[: -len(dsm_suffix)]: p for p in Path(dsm_dir).rglob(f"*{dsm_suffix}{ext}")}
    dtm = {p.stem[: -len(dtm_suffix)]: p for p in Path(dtm_dir).rglob(f"*{dtm_suffix}{ext}")}
    keys = sorted(set(dsm) & set(dtm))
    return [(k, dsm[k], dtm[k]) for k in keys], sorted(set(dsm) - set(dtm)), sorted(set(dtm) - set(dsm))


def write_vrt(tiles, path, crs, nodata):
    """GDAL virtual mosaic (XML) with relative paths. Every tile must share the pixel size and lie on a common grid
    (origins at multiples of the pixel size), so each tile is only shifted, never resampled. Where two tiles overlap,
    the last one (alphabetical order) wins, as in gdalbuildvrt."""
    info = []
    for t in tiles:
        with rasterio.open(t) as r:
            info.append((Path(t).name, r.bounds, r.width, r.height, r.res))
    res = info[0][4][0]
    assert all(i[4] == (res, res) for i in info), "all tiles must have the same square pixel"
    x0 = min(b.left for _, b, _, _, _ in info); y1 = max(b.top for _, b, _, _, _ in info)
    x1 = max(b.right for _, b, _, _, _ in info); y0 = min(b.bottom for _, b, _, _, _ in info)
    W, H = round((x1 - x0) / res), round((y1 - y0) / res)
    src = []
    for name, b, w, h, _ in info:
        cx, cy = (b.left - x0) / res, (y1 - b.top) / res
        assert abs(cx - round(cx)) < 1e-6 and abs(cy - round(cy)) < 1e-6, f"{name} is not on the common grid"
        src.append(f'    <ComplexSource>\n      <SourceFilename relativeToVRT="1">{name}</SourceFilename>\n'
                   f'      <SourceBand>1</SourceBand>\n      <SrcRect xOff="0" yOff="0" xSize="{w}" ySize="{h}" />\n'
                   f'      <DstRect xOff="{round(cx)}" yOff="{round(cy)}" xSize="{w}" ySize="{h}" />\n'
                   f'      <NODATA>{nodata}</NODATA>\n    </ComplexSource>')
    wkt = rasterio.crs.CRS.from_string(crs).to_wkt()
    for a, b in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ('"', "&quot;")):
        wkt = wkt.replace(a, b)
    Path(path).write_text(
        f'<VRTDataset rasterXSize="{W}" rasterYSize="{H}">\n  <SRS>{wkt}</SRS>\n'
        f'  <GeoTransform>{x0}, {res}, 0, {y1}, 0, -{res}</GeoTransform>\n'
        f'  <VRTRasterBand dataType="Int16" band="1">\n    <NoDataValue>{nodata}</NoDataValue>\n'
        + "\n".join(src) + "\n  </VRTRasterBand>\n</VRTDataset>\n", encoding="utf-8")


def tile_boundary_check(tile_bounds, vrt_path, footprints, nodata, threshold_dm=25,
                        near_m=200, min_overlap_m=2000, gap_m=60, strip_m=300, min_footprints=50):
    """Do neighbouring tiles fit together? For each shared boundary, the nDSM inside the footprints is compared in a
    strip of `strip_m` on each side (leaving `gap_m` free at the boundary). A DTM that failed to remove buildings in one
    tile would show up as a jump in the share of elevated pixels."""
    si = footprints.sindex
    rows = []
    with rasterio.open(vrt_path) as vr:
        for a, ba in tile_bounds.items():
            for b, bb in tile_bounds.items():
                for kind in ("south", "east"):
                    if kind == "south" and abs(ba.bottom - bb.top) < near_m and \
                            min(ba.right, bb.right) - max(ba.left, bb.left) > min_overlap_m:
                        x0, x1, y = max(ba.left, bb.left), min(ba.right, bb.right), (ba.bottom + bb.top) / 2
                        sides = {a: (x0, y + gap_m, x1, y + gap_m + strip_m), b: (x0, y - gap_m - strip_m, x1, y - gap_m)}
                    elif kind == "east" and abs(ba.right - bb.left) < near_m and \
                            min(ba.top, bb.top) - max(ba.bottom, bb.bottom) > min_overlap_m:
                        y0, y1, x = max(ba.bottom, bb.bottom), min(ba.top, bb.top), (ba.right + bb.left) / 2
                        sides = {a: (x - gap_m - strip_m, y0, x - gap_m, y1), b: (x + gap_m, y0, x + gap_m + strip_m, y1)}
                    else:
                        continue
                    res = {}
                    for t, bx in sides.items():
                        w = from_bounds(*bx, vr.transform).round_offsets().round_lengths()
                        nd = vr.read(1, window=w)
                        geoms = footprints.geometry.values[si.query(box(*bx))]
                        if len(geoms) < min_footprints:
                            break
                        m = rasterize(((g, 1) for g in geoms), out_shape=nd.shape, transform=vr.window_transform(w),
                                      dtype="uint8").astype(bool) & (nd != nodata)
                        v = nd[m]
                        res[t] = (len(geoms), 100 * (v >= threshold_dm).mean())
                    if len(res) == 2:
                        rows.append(dict(tile_1=a, tile_2=b, boundary=kind, footprints_1=res[a][0],
                                         footprints_2=res[b][0], elevated_1_pct=res[a][1], elevated_2_pct=res[b][1]))
    t = pd.DataFrame(rows, columns=["tile_1", "tile_2", "boundary", "footprints_1", "footprints_2",
                                    "elevated_1_pct", "elevated_2_pct"])
    t["jump_pp"] = t.elevated_2_pct - t.elevated_1_pct
    return t.round(2)


# ==================================================================================================== 4. Mask
def read_mask_layer(spec, crs):
    """One mask layer: dict(path=..., layer=None, column=None, keep=None, drop=None) -> GeoSeries in `crs`."""
    cols = [spec["column"]] if spec.get("column") else None
    g = gpd.read_file(spec["path"], layer=spec.get("layer"), columns=cols)
    if spec.get("keep") is not None:
        g = g[g[spec["column"]].isin(spec["keep"])]
    if spec.get("drop") is not None:
        g = g[~g[spec["column"]].isin(spec["drop"])]
    g = g.to_crs(crs).geometry
    return g[g.notna() & ~g.is_empty].reset_index(drop=True)


def build_mask(include_spec, exclude_specs, crs):
    """Returns (include, exclude) as GeoSeries. include = None means the whole study area."""
    include = read_mask_layer(include_spec, crs) if include_spec else None
    parts = [read_mask_layer(s, crs) for s in exclude_specs]
    exclude = gpd.GeoSeries(pd.concat(parts, ignore_index=True), crs=crs) if parts else gpd.GeoSeries([], crs=crs)
    return include, exclude


def _burn(geoms, shape_, transform, values=None, dtype="uint8"):
    """Rasterises geometries on a block (pixel centre rule). Without values, burns 1."""
    geoms = [g for g in geoms if g is not None]
    if not geoms:
        return np.zeros(shape_, dtype)
    vals = values if values is not None else [1] * len(geoms)
    return rasterize(zip(geoms, vals), out_shape=shape_, transform=transform, fill=0, dtype=dtype)


def _query(gs, area):
    return gs.values[gs.sindex.query(area, predicate="intersects")] if len(gs) else []


# ==================================================================================================== 5. Area evaluation
def area_variables(sources, consensus, thresholds_dm):
    """Names of the pixel counts. D = pixel with nDSM data; M = inside the mask; E<t> = elevated (>= t dm) inside M.
    <s>|D: footprint of s on data; <s>|DM: ... inside M; <s>|outM: ... outside M; <s>|E<t>: footprint on elevated
    pixel (anywhere); <s>|ME<t>: footprint on elevated pixel inside M. C<k>|E and C<k>|noE: pixels of M (elevated or
    not, main threshold) covered by exactly k databases of the consensus."""
    v = ["D", "M", "DM"] + [f"E{t}" for t in thresholds_dm]
    for s in sources:
        v += [f"{s}|D", f"{s}|DM", f"{s}|outM"] + [f"{s}|E{t}" for t in thresholds_dm] + [f"{s}|ME{t}" for t in thresholds_dm]
    v += [f"C{k}|E" for k in range(len(consensus) + 1)] + [f"C{k}|noE" for k in range(len(consensus) + 1)]
    return v


def _footprint_pixels(lab, nd, n, thresholds_dm, nodata):
    """Per label 1..n: pixels, pixels with data and pixels at or above each threshold."""
    sel = lab > 0
    L, z = lab[sel], nd[sel]
    px = np.bincount(L, minlength=n + 1)
    ok = z != nodata
    L, z = L[ok], np.maximum(z[ok], 0)
    px_data = np.bincount(L, minlength=n + 1)
    ge = {t: np.bincount(L[z >= t], minlength=n + 1) for t in thresholds_dm}
    return px, px_data, ge


def evaluate_area(vrt_path, footprints, districts, include, exclude, consensus, thresholds_dm, main_dm,
                  block_m, margin_m, cell_m, nodata, test_blocks=None, log=print):
    """Pixel-based evaluation of every database against the nDSM, block by block.

    Returns
        counts      dict variable -> array (district 0..n, cell): pixel counts (see area_variables)
        per_fp      dict source -> DataFrame, one row per footprint (same order as the working copy):
                    px (pixels whose centre falls in the footprint), px_data (with nDSM data), ge<t> (elevated),
                    hidden (True when smaller footprints of the same database took all its pixels; it is then
                    rasterised alone), at_point (footprint smaller than a pixel: the pixel of its interior point is used)
        meta        grid of the counting cells and names of the districts
    Two overlapping footprints of the same database: the pixel goes to the smaller one (they are drawn largest first).
    """
    vr = rasterio.open(vrt_path)
    T = vr.transform
    res = T.a
    B, MARGIN, CELL = round(block_m / res), round(margin_m / res), round(cell_m / res)
    srcs = {}
    for s, g in footprints.items():
        rp = g.geometry.representative_point()
        srcs[s] = dict(g=g, x=rp.x.values, y=rp.y.values, si=g.sindex)
    nb_f, nb_c = -(-vr.height // B), -(-vr.width // B)
    nc_f, nc_c = -(-vr.height // CELL), -(-vr.width // CELL)
    NC, NA = nc_f * nc_c, len(districts) + 1
    VARS = area_variables(list(footprints), consensus, thresholds_dm)
    counts = {v: np.zeros(NA * NC, dtype="int64") for v in VARS}
    dist_geom = districts.geometry
    inc = include if include is not None else dist_geom     # without a mask layer, M = the whole study area

    # every footprint is processed in the block that contains its interior point
    per_fp = {}
    for s, d in srcs.items():
        col = np.floor((d["x"] - T.c) / (res * B)).astype(int)
        row = np.floor((T.f - d["y"]) / (res * B)).astype(int)
        blk = np.where((col >= 0) & (col < nb_c) & (row >= 0) & (row < nb_f), row * nb_c + col, -1)
        n = len(d["g"])
        per_fp[s] = dict(px=np.zeros(n, "int32"), px_data=np.zeros(n, "int32"), at_point=np.zeros(n, bool),
                         hidden=np.zeros(n, bool), **{f"ge{t}": np.zeros(n, "int32") for t in thresholds_dm})
        d["by_block"] = pd.Series(np.arange(n)).groupby(blk).apply(np.asarray).to_dict()

    done = 0
    for bf in range(nb_f):
        for bc in range(nb_c):
            if test_blocks and done >= test_blocks:
                break
            r0, c0 = bf * B, bc * B
            h, w = min(B, vr.height - r0), min(B, vr.width - c0)
            rr0, cc0 = max(r0 - MARGIN, 0), max(c0 - MARGIN, 0)
            rr1, cc1 = min(r0 + h + MARGIN, vr.height), min(c0 + w + MARGIN, vr.width)
            wbuf = Window(cc0, rr0, cc1 - cc0, rr1 - rr0)
            nd = vr.read(1, window=wbuf)
            if not (nd != nodata).any():
                continue
            tb = vr.window_transform(wbuf)
            core = (slice(r0 - rr0, r0 - rr0 + h), slice(c0 - cc0, c0 - cc0 + w))
            tc = vr.window_transform(Window(c0, r0, w, h))
            area = box(*rasterio.windows.bounds(Window(c0, r0, w, h), T))
            shp = (h, w)

            # ---- pixel counts on the core of the block ----
            ndc = nd[core]
            D = ndc != nodata
            ka = _burn(dist_geom, shp, tc, districts.k, dtype="int32")
            inside = ka > 0
            if (D & inside).any():
                M = _burn(_query(inc, area), shp, tc).astype(bool)
                M &= ~_burn(_query(exclude, area), shp, tc).astype(bool)
                ge = {t: D & (ndc >= t) for t in thresholds_dm}
                rows_g = (np.arange(r0, r0 + h) // CELL)[:, None]
                cols_g = (np.arange(c0, c0 + w) // CELL)[None, :]
                key = (ka.astype("int64") * NC + rows_g * nc_c + cols_g)[inside]

                def add(name, m):
                    counts[name] += np.bincount(key, weights=m[inside], minlength=NA * NC).astype("int64")
                add("D", D); add("M", M); add("DM", D & M)
                for t in thresholds_dm:
                    add(f"E{t}", ge[t] & M)
                cnt = np.zeros(shp, "uint8")
                for s, d in srcs.items():
                    F = _burn(d["g"].geometry.values[d["si"].query(area, predicate="intersects")], shp, tc).astype(bool)
                    if s in consensus:
                        cnt += F
                    add(f"{s}|D", F & D); add(f"{s}|DM", F & D & M); add(f"{s}|outM", F & D & ~M)
                    for t in thresholds_dm:
                        add(f"{s}|E{t}", F & ge[t]); add(f"{s}|ME{t}", F & ge[t] & M)
                for k in range(len(consensus) + 1):
                    add(f"C{k}|E", (cnt == k) & ge[main_dm] & M)
                    add(f"C{k}|noE", (cnt == k) & D & ~ge[main_dm] & M)

            # ---- pixels of each footprint (on the block plus its margin) ----
            for s, d in srcs.items():
                idx = d["by_block"].get(bf * nb_c + bc)
                if idx is None:
                    continue
                g = d["g"].geometry.values[idx]
                order = np.argsort(-d["g"].area_m2.values[idx])            # largest first, smaller ones on top
                idx, g = idx[order], g[order]
                lab = _burn(g, nd.shape, tb, np.arange(1, len(idx) + 1), dtype="int32")
                px, pxd, gec = _footprint_pixels(lab, nd, len(idx), thresholds_dm, nodata)
                r = per_fp[s]
                r["px"][idx], r["px_data"][idx] = px[1:], pxd[1:]
                for t in thresholds_dm:
                    r[f"ge{t}"][idx] = gec[t][1:]
                # px = 0 has two causes: (a) smaller footprints of the same database took all its pixels (hidden),
                # (b) the footprint is smaller than one pixel. Hidden ones are rasterised alone and measured fully.
                zero = px[1:] == 0
                if zero.any():
                    jj = np.flatnonzero(zero)
                    lab2 = _burn(g[jj], nd.shape, tb, np.arange(1, len(jj) + 1), dtype="int32")
                    px2, pxd2, gec2 = _footprint_pixels(lab2, nd, len(jj), thresholds_dm, nodata)
                    hid = px2[1:] > 0
                    if hid.any():
                        jt = idx[jj[hid]]
                        r["hidden"][jt] = True
                        r["px"][jt], r["px_data"][jt] = px2[1:][hid], pxd2[1:][hid]
                        for t in thresholds_dm:
                            r[f"ge{t}"][jt] = gec2[t][1:][hid]
                    zero[jj[hid]] = False
                if zero.any():
                    j = idx[zero]
                    rr, cc = rasterio.transform.rowcol(tb, d["x"][j], d["y"][j])
                    rr, cc = np.clip(rr, 0, nd.shape[0] - 1), np.clip(cc, 0, nd.shape[1] - 1)
                    z = nd[rr, cc]
                    ok = z != nodata
                    zz = np.maximum(z, 0)
                    r["at_point"][j] = True
                    r["px_data"][j] = ok
                    for t in thresholds_dm:
                        r[f"ge{t}"][j] = ok & (zz >= t)
            done += 1
            log(f"block {bf:>2},{bc:>2}  ({done} with data)")
    vr.close()
    counts = {v: c.reshape(NA, NC) for v, c in counts.items()}
    per_fp = {s: pd.DataFrame(r).assign(district=footprints[s]["district"].values, area_m2=footprints[s]["area_m2"].values)
              for s, r in per_fp.items()}
    meta = dict(districts=[""] + list(districts.district), nc_f=nc_f, nc_c=nc_c, transform=np.array(T)[:6],
                cell_px=CELL, res=res)
    return counts, per_fp, meta


def save_area(counts, per_fp, meta, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for s, df in per_fp.items():
        df.to_parquet(folder / f"footprints_{s}.parquet", index=False)
    names = list(counts)
    np.savez_compressed(folder / "pixel_counts.npz", variables=np.array(names), districts=np.array(meta["districts"]),
                        nc_f=meta["nc_f"], nc_c=meta["nc_c"], transform=meta["transform"], cell_px=meta["cell_px"],
                        res=meta["res"], **{f"v{i}": counts[v] for i, v in enumerate(names)})


def load_area(folder, sources):
    folder = Path(folder)
    z = np.load(folder / "pixel_counts.npz")
    counts = {v: z[f"v{i}"] for i, v in enumerate(z["variables"])}
    per_fp = {s: pd.read_parquet(folder / f"footprints_{s}.parquet") for s in sources}
    meta = dict(districts=list(z["districts"]), nc_f=int(z["nc_f"]), nc_c=int(z["nc_c"]), transform=z["transform"],
                cell_px=int(z["cell_px"]), res=float(z["res"]))
    return counts, per_fp, meta


# ==================================================================================================== 6. Object evaluation
def hex_grid(boundary, apothem, crs):
    """Flat-top hexagons of the given apothem (m) that touch the boundary polygon, numbered 1..n."""
    side = 2 * apothem / math.sqrt(3)
    x0, y0, x1, y1 = boundary.bounds
    hexs, i, x = [], 0, x0 - side
    while x < x1 + side:
        y = y0 - apothem - (apothem if i % 2 else 0)
        while y < y1 + 2 * apothem:
            hexs.append(Polygon([(x + side * math.cos(math.radians(a)), y + side * math.sin(math.radians(a)))
                                 for a in range(0, 360, 60)]))
            y += 2 * apothem
        x += 1.5 * side
        i += 1
    g = gpd.GeoDataFrame(geometry=hexs, crs=crs)
    g = g[g.intersects(boundary)].reset_index(drop=True)
    g["hexagon"] = np.arange(1, len(g) + 1, dtype="int32")
    return g


EIGHT = np.ones((3, 3), bool)   # 8-neighbour connectivity


def evaluate_objects(vrt_path, footprints, boundary, include, exclude, hexes, threshold_dm, min_px, pair_rule,
                     block_m, margin_m, nodata, test_blocks=None, log=print):
    """Object-based evaluation (hybrid method): reference objects from the nDSM, pairing rule and IoU.

    Reference: elevated pixels E = nDSM >= threshold inside the mask M; objects = 8-connected components of E with at
    least `min_px` pixels (smaller groups still count in the area metrics). A footprint f and an object o form a
    significant pair when area(f n o) / area(f) > pair_rule. Each object belongs to the block that contains its
    centroid; the margin of the block keeps objects and footprints whole.

    Returns
        objects     DataFrame, one row per object: oid, px, cx, cy, hexagon, truncated, and for each database s:
                    n_<s> (matched footprints), inter_<s> (sum of intersections, px), af_<s> (sum of their areas, px)
        per_fp      dict s -> DataFrame, one row per footprint: apx (area in px), inter (px of its best pair), oid,
                    cov (inter / apx), evaluated (interior point on M with data), matched (cov > pair_rule), hexagon
        pix         dict of pixel counts per hexagon: DM (evaluable), E (elevated), <s>|TP, <s>|FP
    """
    vr = rasterio.open(vrt_path)
    T = vr.transform
    res = T.a
    B, MARGIN = round(block_m / res), round(margin_m / res)
    NH = len(hexes) + 1
    srcs = {}
    for s, g in footprints.items():
        rp = gpd.GeoDataFrame(geometry=g.geometry.representative_point(), crs=g.crs)
        hx = gpd.sjoin(rp, hexes[["hexagon", "geometry"]], how="left", predicate="within")
        hx = hx[~hx.index.duplicated()]["hexagon"].fillna(0).astype("int32").values
        srcs[s] = dict(g=g, x=rp.geometry.x.values, y=rp.geometry.y.values, si=g.sindex, hex=hx)
    nb_f, nb_c = -(-vr.height // B), -(-vr.width // B)
    per_fp, by_block = {}, {}
    for s, d in srcs.items():
        col = np.floor((d["x"] - T.c) / (res * B)).astype(int)
        row = np.floor((T.f - d["y"]) / (res * B)).astype(int)
        by_block[s] = np.where((col >= 0) & (col < nb_c) & (row >= 0) & (row < nb_f), row * nb_c + col, -1)
        n = len(d["g"])
        per_fp[s] = dict(apx=np.zeros(n, "f4"), inter=np.zeros(n, "f4"), oid=np.full(n, -1, "int64"),
                         cov=np.zeros(n, "f4"), evaluated=np.zeros(n, bool))
    pix = {k: np.zeros(NH, "int64") for k in ["DM", "E"] + [f"{s}|TP" for s in srcs] + [f"{s}|FP" for s in srcs]}
    objects, done = [], 0
    for bf in range(nb_f):
        for bc in range(nb_c):
            if test_blocks and done >= test_blocks:
                break
            bid = bf * nb_c + bc
            r0, c0 = bf * B, bc * B
            h, w = min(B, vr.height - r0), min(B, vr.width - c0)
            rr0, cc0 = max(r0 - MARGIN, 0), max(c0 - MARGIN, 0)
            rr1, cc1 = min(r0 + h + MARGIN, vr.height), min(c0 + w + MARGIN, vr.width)
            wbuf = Window(cc0, rr0, cc1 - cc0, rr1 - rr0)
            nd = vr.read(1, window=wbuf)
            D = nd != nodata
            if not D[r0 - rr0:r0 - rr0 + h, c0 - cc0:c0 - cc0 + w].any():
                continue
            tb = vr.window_transform(wbuf)
            shp = nd.shape
            area = box(*rasterio.windows.bounds(wbuf, T))

            inside = _burn([boundary], shp, tb).astype(bool)
            M = _burn(_query(include, area), shp, tb).astype(bool) if include is not None else inside.copy()
            M &= ~_burn(_query(exclude, area), shp, tb).astype(bool)
            M &= inside
            DM = D & M
            E = DM & (nd >= threshold_dm)
            hq = hexes.sindex.query(area, predicate="intersects")
            HX = _burn(hexes.geometry.values[hq], shp, tb, hexes.hexagon.values[hq], dtype="int32")

            # core of the block: pixel counts and ownership of objects
            core = np.zeros(shp, bool)
            core[r0 - rr0:r0 - rr0 + h, c0 - cc0:c0 - cc0 + w] = True
            hc = HX[core]
            pix["DM"] += np.bincount(hc, weights=DM[core], minlength=NH).astype("int64")
            pix["E"] += np.bincount(hc, weights=E[core], minlength=NH).astype("int64")

            # ---- reference objects: 8-connected components of the elevated pixels ----
            obj, nobj = ndimage.label(E, structure=EIGHT)
            opx = np.bincount(obj.ravel(), minlength=nobj + 1)
            ri, ci = np.indices(shp)
            cy_ = np.bincount(obj.ravel(), weights=ri.ravel(), minlength=nobj + 1) / np.maximum(opx, 1)
            cx_ = np.bincount(obj.ravel(), weights=ci.ravel(), minlength=nobj + 1) / np.maximum(opx, 1)
            fr, fc = np.round(cy_).astype(int), np.round(cx_).astype(int)
            own = np.zeros(nobj + 1, bool)
            own[1:] = (fr[1:] >= r0 - rr0) & (fr[1:] < r0 - rr0 + h) & (fc[1:] >= c0 - cc0) & (fc[1:] < c0 - cc0 + w)
            valid = opx >= min_px
            valid[0] = False
            edge = np.zeros(nobj + 1, bool)          # objects touching the edge of the window (not of the mosaic)
            for side, mosaic_edge in ((obj[0, :], rr0 == 0), (obj[-1, :], rr1 == vr.height),
                                      (obj[:, 0], cc0 == 0), (obj[:, -1], cc1 == vr.width)):
                if not mosaic_edge:
                    edge[np.unique(side)] = True
            edge[0] = False
            sel = own & valid
            o_ids = np.flatnonzero(sel)
            ob = dict(oid=bid * 10_000_000 + o_ids, px=opx[o_ids].astype("int32"),
                      cx=(tb.c + (cx_[o_ids] + 0.5) * res).astype("f8"), cy=(tb.f - (cy_[o_ids] + 0.5) * res).astype("f8"),
                      hexagon=HX[np.clip(fr[o_ids], 0, shp[0] - 1), np.clip(fc[o_ids], 0, shp[1] - 1)],
                      truncated=edge[o_ids])
            pos = np.full(nobj + 1, -1)
            pos[o_ids] = np.arange(len(o_ids))
            objv = np.where(valid[obj], obj, 0)      # valid objects only (no noise)

            # ---- each database ----
            for s, d in srcs.items():
                ids = d["si"].query(area, predicate="intersects")
                ob[f"n_{s}"] = np.zeros(len(o_ids), "int32")
                ob[f"inter_{s}"] = np.zeros(len(o_ids), "f8")
                ob[f"af_{s}"] = np.zeros(len(o_ids), "f8")
                if len(ids) == 0:
                    continue
                ids = ids[np.argsort(-d["g"].area_m2.values[ids])]          # largest first, smaller ones on top
                lab = _burn(d["g"].geometry.values[ids], shp, tb, np.arange(1, len(ids) + 1), dtype="int32")
                F = lab > 0
                pix[f"{s}|TP"] += np.bincount(hc, weights=(F & E)[core], minlength=NH).astype("int64")
                pix[f"{s}|FP"] += np.bincount(hc, weights=(F & DM & ~E)[core], minlength=NH).astype("int64")
                fpx = np.bincount(lab.ravel(), minlength=len(ids) + 1).astype("f8")
                nopx = np.flatnonzero(fpx[1:] == 0)                       # smaller than a pixel, or hidden
                both = F & (objv > 0)
                key = lab[both].astype("int64") * (nobj + 1) + objv[both]
                u, cnt = np.unique(key, return_counts=True)
                fl, ol = u // (nobj + 1), u % (nobj + 1)
                cntf = cnt.astype("f8")
                if len(nopx):                                             # measured at the pixel of the interior point
                    j = ids[nopx]
                    rr, cc = rasterio.transform.rowcol(tb, d["x"][j], d["y"][j])
                    rr, cc = np.clip(rr, 0, shp[0] - 1), np.clip(cc, 0, shp[1] - 1)
                    o_p = objv[rr, cc]
                    a_p = np.maximum(d["g"].area_m2.values[j] / (res * res), 1e-3)
                    fpx[nopx + 1] = a_p
                    k = o_p > 0
                    fl = np.concatenate([fl, nopx[k] + 1]); ol = np.concatenate([ol, o_p[k]])
                    cntf = np.concatenate([cntf, a_p[k]])
                cov = cntf / fpx[fl]
                if len(fl):                                               # best pair of each footprint
                    o2 = np.lexsort((-cntf, fl))
                    first = np.r_[True, fl[o2][1:] != fl[o2][:-1]]
                    mfl, mol, mcnt, mcov = fl[o2][first], ol[o2][first], cntf[o2][first], cov[o2][first]
                else:
                    mfl = mol = np.zeros(0, int); mcnt = mcov = np.zeros(0)
                mine = by_block[s][ids] == bid                            # footprints owned by this block
                r = per_fp[s]
                jj = ids[mine]
                r["apx"][jj] = fpx[1:][mine]
                rj, cj = rasterio.transform.rowcol(tb, d["x"][jj], d["y"][jj])
                r["evaluated"][jj] = DM[np.clip(rj, 0, shp[0] - 1), np.clip(cj, 0, shp[1] - 1)]
                pm = mine[mfl - 1]
                jm = ids[mfl[pm] - 1]
                r["inter"][jm] = mcnt[pm]
                r["cov"][jm] = mcov[pm]
                og = np.where(pos[mol[pm]] >= 0, bid * 10_000_000 + mol[pm], -2)   # -2: object of another block
                r["oid"][jm] = np.where(mcov[pm] > pair_rule, og, -1)
                sig = (cov > pair_rule) & sel[ol]                         # significant pairs of objects of this block
                if sig.any():
                    p = pos[ol[sig]]
                    ob[f"n_{s}"] += np.bincount(p, minlength=len(o_ids)).astype("int32")
                    ob[f"inter_{s}"] += np.bincount(p, weights=cntf[sig], minlength=len(o_ids))
                    ob[f"af_{s}"] += np.bincount(p, weights=fpx[fl[sig]], minlength=len(o_ids))
            objects.append(pd.DataFrame(ob))
            done += 1
            log(f"block {bf:>2},{bc:>2}  ({done} with data)  objects {len(o_ids):>7,}")
    vr.close()
    objs = pd.concat(objects, ignore_index=True)
    out = {}
    for s, d in srcs.items():
        df = pd.DataFrame(per_fp[s])
        df["matched"] = df["cov"] > pair_rule
        df["hexagon"] = d["hex"]
        df["area_m2"] = d["g"].area_m2.values
        out[s] = df
    return objs, out, pix


def save_objects(objs, per_fp, pix, hexes, folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    objs.to_parquet(folder / "objects.parquet", index=False)
    for s, df in per_fp.items():
        df.to_parquet(folder / f"footprints_{s}.parquet", index=False)
    np.savez_compressed(folder / "pixels_hex.npz", **{k.replace("|", "__"): v for k, v in pix.items()})
    write_gpkg(hexes, folder / "hexagons.gpkg", layer="hexagons")


def load_objects(folder, sources):
    folder = Path(folder)
    objs = pd.read_parquet(folder / "objects.parquet")
    per_fp = {s: pd.read_parquet(folder / f"footprints_{s}.parquet") for s in sources}
    z = np.load(folder / "pixels_hex.npz")
    pix = {k.replace("__", "|"): z[k] for k in z.files}
    hexes = gpd.read_file(folder / "hexagons.gpkg", layer="hexagons")
    return objs, per_fp, pix, hexes


def quality(completeness, correctness):
    """Quality from completeness and correctness when their true positives are not the same set
    (object-based evaluation): 1 / (1/Comp + 1/Corr - 1) (Rutzinger et al., 2009)."""
    if completeness > 0 and correctness > 0:
        return 1 / (1 / completeness + 1 / correctness - 1)
    return np.nan
