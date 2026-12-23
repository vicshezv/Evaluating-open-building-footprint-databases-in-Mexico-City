# Datos de entrada

*In English: [README.md](README.md)*

El código no incluye datos. Descarga cada producto (fuentes y versiones en el cuaderno 00) y colócalo como se indica
abajo.

Coloca los archivos en estas carpetas **antes** de correr el cuaderno 01. El código solo los lee; nunca los modifica.
Los nombres de las carpetas se fijan en `config.py` y ahí se pueden cambiar.

| Carpeta | Qué va ahí | Formato |
|---|---|---|
| `data/study_area/` | Límite del área de estudio (CDMX: capa municipal `2026_1_09_MUN` del Marco Geoestadístico 2026 del INEGI, entidad 09). Uno o varios polígonos; una columna con el nombre de cada distrito es opcional (`DISTRICT_FIELD`) | Shapefile (con todos sus archivos), GeoPackage o GeoJSON |
| `data/dem/dsm/` | Hojas del MDS, descomprimidas | GeoTIFF, un archivo por hoja, nombre `<clave>_ms.tif`; se permiten subcarpetas |
| `data/dem/dtm/` | Hojas del MDT, con las mismas claves que el MDS | GeoTIFF, `<clave>_mt.tif` |
| `data/mask/` | Capas de la máscara de suelo construible (CDMX: manzanas `2026_1_09_M` y áreas de servicio `2026_1_09_SIA`). Opcional en otros lugares (ver cuaderno 03) | Shapefile o GeoPackage |
| `data/downloads/osm/` | Shapefiles "free" de Geofabrik del país: `gis_osm_buildings_a_free_1.shp`, `gis_osm_landuse_a_free_1.shp`, `gis_osm_water_a_free_1.shp` (con sus archivos complementarios) | Shapefile |
| `data/downloads/microsoft/` | Los archivos de Microsoft que cubren el área de estudio, tal como se descargan | `*.csv.gz` (líneas GeoJSON) o `*.geojsonl` |
| `data/downloads/google/` | El archivo de Google Open Buildings de la celda S2 | `<celda>_buildings.csv.gz` |
| `data/downloads/overture/` | Nada: el cuaderno 01 descarga los edificios con el cliente oficial `overturemaps` | GeoParquet |
| `data/downloads/gba/` | Las dos partes de la tesela de GlobalBuildingAtlas (ODbL y CC BY-NC) | GeoJSON |

Todo lo que escribe el código va a `outputs/intermediate/` (copias de trabajo, nDSM, archivos de evaluación) y a
`outputs/tables/` (resultados en CSV).
