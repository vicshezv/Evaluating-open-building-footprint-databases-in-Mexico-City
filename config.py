"""Parameters of the workflow  |  Parámetros del flujo de trabajo.

EN  This is the only file you need to edit to apply the method to another city. The values below reproduce the
    Mexico City case of the chapter. Every input lives under `data/` and every output is written under `outputs/`.
ES  Es el único archivo que hay que editar para aplicar el método a otra ciudad. Los valores de abajo reproducen el
    caso de la Ciudad de México del capítulo. Todos los insumos van en `data/` y todas las salidas se escriben en
    `outputs/`.

See data/README.md (EN) or data/LEEME.md (ES) for what to put in each folder and in which format.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"                      # inputs (read only)            | insumos (solo lectura)
OUT = ROOT / "outputs"                    # everything the code writes   | todo lo que escribe el código
INTERMEDIATE = OUT / "intermediate"       # working copies, nDSM, evaluation files
TABLES = OUT / "tables"                   # result tables (CSV)

# ------------------------------------------------------------------------------------------------ 1. Study area
# EN Polygon layer of the study area (any format GeoPandas reads). It may hold several polygons (districts).
# ES Capa de polígonos del área de estudio (cualquier formato que lea GeoPandas). Puede tener varios (distritos).
STUDY_AREA = DATA / "study_area" / "2026_1_09_MUN.shp"   # Mexico City: the 16 boroughs (INEGI)
DISTRICT_FIELD = "NOMGEO"     # column with the district name; None = the whole area is one unit
DISTRICT_ORDER = "CVE_MUN"    # column used to sort the districts (only changes the order of the tables); or None

# EN Metric coordinate system used for every layer. "auto" = the WGS 84 / UTM zone that contains the centre of
#    the study area (EPSG:32614 for Mexico City). Any projected CRS in metres can be written instead, e.g. "EPSG:32614".
# ES Sistema de coordenadas métrico de todas las capas. "auto" = la zona WGS 84 / UTM que contiene el centro del área
#    de estudio (EPSG:32614 en la CDMX). Se puede escribir cualquier CRS proyectado en metros, p. ej. "EPSG:32614".
WORK_CRS = "auto"

# ------------------------------------------------------------------------------------------------ 2. Elevation models
# EN Surface (DSM) and terrain (DTM) models as GeoTIFF tiles. A DSM tile and a DTM tile are paired by their name:
#    <key><DSM_SUFFIX>.tif and <key><DTM_SUFFIX>.tif (INEGI: e14a39d1_ms.tif and e14a39d1_mt.tif). Sub-folders are allowed.
# ES Modelos de superficie (MDS) y de terreno (MDT) en hojas GeoTIFF. Cada hoja del MDS se empareja con la del MDT
#    por su nombre: <clave><DSM_SUFFIX>.tif y <clave><DTM_SUFFIX>.tif (INEGI: e14a39d1_ms.tif y e14a39d1_mt.tif).
DSM_DIR = DATA / "dem" / "dsm"
DTM_DIR = DATA / "dem" / "dtm"
DSM_SUFFIX = "_ms"
DTM_SUFFIX = "_mt"

# ------------------------------------------------------------------------------------------------ 3. Footprint databases
DOWNLOADS = DATA / "downloads"
OSM_DIR = DOWNLOADS / "osm"                       # Geofabrik "free" shapefiles: gis_osm_<layer>_free_1.shp
MICROSOFT_DIR = DOWNLOADS / "microsoft"           # part-*.csv.gz or *.geojsonl (one GeoJSON feature per line)
GOOGLE_FILE = DOWNLOADS / "google" / "85d_buildings.csv.gz"   # Open Buildings v3, one S2 cell
OVERTURE_RELEASE = "2026-11-18.0"                 # fixed release, so that the download can be repeated
OVERTURE_FILE = DOWNLOADS / "overture" / f"overture_{OVERTURE_RELEASE}_buildings.parquet"   # written by notebook 01
GBA_FILES = {                                     # GlobalBuildingAtlas tile, its two licence parts
    "odbl": DOWNLOADS / "gba" / "w100_n20_w095_n15.geojson",
    "polygon": DOWNLOADS / "gba" / "w100_n20_w095_n15_polygon.geojson",
}

# EN Databases that are evaluated (key: name in the tables). Remove a line to leave a database out.
# ES Bases que se evalúan (clave: nombre en las tablas). Quita una línea para dejar fuera una base.
SOURCES = {
    "osm": "OpenStreetMap",
    "microsoft": "Microsoft",
    "google": "Google Open Buildings",
    "overture": "Overture",
    "gba": "GlobalBuildingAtlas",
}
# EN Databases counted in the consensus and in the union. GBA and Overture are merges of the others; GBA is left out
#    so that the same footprint is not counted twice (Overture is kept, as in the chapter).
# ES Bases del consenso y de la unión. GBA se deja fuera para no contar dos veces la misma huella.
CONSENSUS = ["osm", "microsoft", "google", "overture"]

# ------------------------------------------------------------------------------------------------ 4. Mask of buildable land (M)
# EN M = polygons where a building can stand, minus polygons where it cannot. With MASK_INCLUDE = None the whole
#    study area is used. Each layer: path, optional layer name, and a filter on one column.
#      drop  = values of `column` that are removed; keep = only these values are used; neither = every feature.
# ES M = polígonos donde puede haber un edificio menos polígonos donde no puede haberlo. Con MASK_INCLUDE = None se
#    usa toda el área de estudio. drop = valores que se quitan; keep = solo esos valores; ninguno = todos.
MASK_INCLUDE = dict(   # INEGI city blocks (manzanas), without medians, parks, roundabouts and under-bridge areas
    path=DATA / "mask" / "2026_1_09_M.shp", column="TIPOMZA",
    drop=["Camellón", "Parque o Jardín", "Glorieta", "Bajo Puente"])
MASK_EXCLUDE = [
    dict(  # INEGI service areas: green, sports and water
        path=DATA / "mask" / "2026_1_09_SIA.shp", column="TIPO",
        keep=["Camellón", "Glorieta", "Jardín", "Parque", "Área Verde", "Áreas Verdes", "Área Deportiva o Recreativa",
              "Cancha", "Unidad Deportiva", "Lago", "Laguna", "Estanque", "Presa", "Bordo"]),
    dict(  # OpenStreetMap vegetation (written by notebook 01 from the Geofabrik extract; available worldwide)
        path=INTERMEDIATE / "osm_landuse.gpkg", column="fclass",
        keep=["forest", "scrub", "park", "grass", "recreation_ground", "orchard", "meadow", "heath", "farmland",
              "allotments"]),
    dict(  # OpenStreetMap water bodies (every feature)
        path=INTERMEDIATE / "osm_water.gpkg"),
]

# ------------------------------------------------------------------------------------------------ 5. Method
THRESHOLDS_M = (2.0, 2.5, 3.0)   # a pixel is "elevated" when nDSM >= threshold; 2.0 and 3.0 are the sensitivity check
MAIN_THRESHOLD_M = 2.5           # about one storey
MIN_OBJECT_PX = 5                # smallest reference object, in pixels (5 x 2.25 m2 = about 11 m2 at 1.5 m)
PAIR_RULE = 0.5                  # footprint f and object o are a pair when area(f n o) / area(f) > 0.5 (Okyere et al., 2025)
LARGE_M2 = 50                    # object metrics repeated for objects and footprints larger than this (Rottensteiner et al., 2014)
HEX_APOTHEM_M = 500              # hexagonal grid (Okyere et al., 2025)
CELL_M = 300                     # square cells used to count pixels by area
BLOCK_M = 3000                   # the nDSM is read in blocks of this size ...
MARGIN_AREA_M = 300              # ... plus this margin in the area evaluation
MARGIN_OBJECTS_M = 600           # ... and this one in the object evaluation (so that objects are not cut)
NODATA = -32768                  # no-data value of the nDSM (stored as int16 in decimetres)
QC_SOURCE = "google"             # footprints used to check the boundaries between DEM tiles (notebook 02)

# ------------------------------------------------------------------------------------------------ 6. Values of the chapter
# EN Only for the Mexico City example: notebook 06 compares what you obtain with what the chapter reports.
# ES Solo para el ejemplo de la CDMX: el cuaderno 06 compara lo que se obtiene con lo que reporta el capítulo.
CHAPTER_VALUES = {
    "Elevated area inside M (km2)": 331.3,
    "Reference objects": 223688,
    "Median object area (m2)": 104,
    "Google: completeness by area (%)": 58.0,
    "Google: quality by area (%)": 53.4,
    "OpenStreetMap: correctness by area (%)": 92.5,
    "Union of the four original databases: completeness (%)": 70.8,
    "Union of the four original databases: correctness (%)": 85.6,
    "Elevated area covered by no database (%)": 29.2,
    "Mean IoU, Overture": 0.45,
    "Mean IoU, Google": 0.50,
    "Hexagons where Google has the highest completeness": 603,
    "Hexagons with a completeness value": 1015,
    "Hexagons where OpenStreetMap has the highest IoU": 82,
}
