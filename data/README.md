# Input data

*En español: [LEEME.md](LEEME.md)*

No data are distributed with the code. Download each product (sources and versions in notebook 00) and place it as
shown below.

Place the files in the folders below **before** running notebook 01. The code only reads them; it never modifies them.
Folder names are set in `config.py` and can be changed there.

| Folder | What goes there | Format |
|---|---|---|
| `data/study_area/` | Boundary of the study area (Mexico City: municipal layer `2026_1_09_MUN` of the INEGI Geostatistical Framework 2026, state 09). One or several polygons; a column with the name of each district is optional (`DISTRICT_FIELD`) | Shapefile (all its companion files), GeoPackage or GeoJSON |
| `data/dem/dsm/` | DSM tiles, unzipped | GeoTIFF, one file per tile, name `<key>_ms.tif`; sub-folders allowed |
| `data/dem/dtm/` | DTM tiles, same keys as the DSM | GeoTIFF, `<key>_mt.tif` |
| `data/mask/` | Layers of the mask of buildable land (Mexico City: city blocks `2026_1_09_M` and service areas `2026_1_09_SIA`). Optional elsewhere (see notebook 03) | Shapefile or GeoPackage |
| `data/downloads/osm/` | Geofabrik "free" shapefiles of the country: `gis_osm_buildings_a_free_1.shp`, `gis_osm_landuse_a_free_1.shp`, `gis_osm_water_a_free_1.shp` (with their companion files) | Shapefile |
| `data/downloads/microsoft/` | The Microsoft files that cover the study area, as downloaded | `*.csv.gz` (GeoJSON lines) or `*.geojsonl` |
| `data/downloads/google/` | The Google Open Buildings file of the S2 cell | `<cell>_buildings.csv.gz` |
| `data/downloads/overture/` | Nothing: notebook 01 downloads the buildings with the official `overturemaps` client | GeoParquet |
| `data/downloads/gba/` | The two parts of the GlobalBuildingAtlas tile (ODbL and CC BY-NC) | GeoJSON |

Everything the code writes goes to `outputs/intermediate/` (working copies, nDSM, evaluation files) and
`outputs/tables/` (results in CSV).
