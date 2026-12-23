# Evaluating open building footprint databases in Mexico City

*Versión en español: [README.es.md](README.es.md)*

Code of the chapter *Evaluating open building footprint databases in Mexico City* (Vargas-Polania, Martínez-Ortega,
Cerón-Portuguez and Sánchez-Vega; Instituto Politécnico Nacional), ECORFAN Handbooks, RINOE Tasa Cero 10th anniversary.

The workflow measures how much of the built-up area each open building footprint database captures, and how much of
what it maps is real. Five databases are compared: OpenStreetMap, Microsoft Global ML Building Footprints, Google Open
Buildings, Overture Maps and GlobalBuildingAtlas. The reference is independent of all of them: the **normalized digital
surface model**, nDSM = DSM − DTM, the height above ground obtained by subtracting a terrain model from a surface model.
Mexico City, with INEGI's 1.5 m models, is the worked example; the same notebooks run for any city that has a surface
and a terrain model on the same grid.

## Method in brief

1. **Prepare the footprints.** Every database is clipped with the same rule: a footprint is kept whole when its interior
   point falls inside the study area. All layers are projected to a metric CRS (WGS 84 / UTM, chosen automatically).
2. **Reference.** nDSM = DSM − DTM, tile by tile. A pixel is *elevated* when nDSM ≥ 2.5 m (2.0 and 3.0 m as a
   sensitivity check).
3. **Mask of buildable land.** City blocks minus green, sports and water areas and minus OpenStreetMap vegetation and
   water; without official blocks, the study area minus those layers.
4. **Area evaluation.** Completeness, correctness and quality (Rutzinger et al., 2009) with pixels; consensus between
   databases.
5. **Object evaluation.** Reference objects are connected groups of elevated pixels. A footprint *f* and an object *o*
   form a pair when area(f ∩ o) / area(f) > 0.5, and the grouped IoU measures shape agreement (rule and IoU from
   Okyere et al., 2025, who used OpenStreetMap as the reference; here OpenStreetMap is evaluated like the others).
6. **Results.** Comparison of the databases, sensitivity, where each database wins (hexagons of 500 m apothem and
   districts), what no database covers, and the gain of combining databases.

Notebook 00 explains the surface and terrain models and lists the data sources; notebook 05 details what is taken from
the guide article and what changes.

## Repository layout

```
config.py            every parameter: files, CRS, thresholds, mask layers (the only file to edit for another city)
footprint_eval.py    functions used by the notebooks
notebooks/en/        the seven notebooks in English
notebooks/es/        the same notebooks in Spanish
data/                inputs (not included; see data/README.md)
outputs/             written by the code: intermediate/ (working copies, nDSM, evaluation files) and tables/ (CSV)
```

## Installation

```bash
conda env create -f environment.yml
conda activate footprints-cdmx
jupyter lab
```

## How to run

1. Download the data and place it as described in [data/README.md](data/README.md) (also in notebook 00).
2. Check `config.py`. For Mexico City nothing needs to change.
3. Run the notebooks in order, from `00` to `06`, in `notebooks/en` or `notebooks/es`. Both versions have the same code
   and write the same outputs.

Notebooks 04 and 05 are the heavy ones: a few hours each for the whole of Mexico City on a laptop. Both have a
`TEST_BLOCKS` parameter for a quick test, and a `RUN` parameter to read results already saved instead of computing them
again.

## Applying the method to another city

Edit `config.py`:

- `STUDY_AREA` and `DISTRICT_FIELD`: boundary of the city and, optionally, the column with the district names.
- `DSM_DIR`, `DTM_DIR`, `DSM_SUFFIX`, `DTM_SUFFIX`: the elevation tiles and how their names pair.
- The download paths of each database, and `SOURCES` to leave out a database that does not cover the area.
- `MASK_INCLUDE = None` if there are no official city blocks; `MASK_EXCLUDE` keeps the OpenStreetMap vegetation and water.
- `CHAPTER_VALUES = {}` (these are the values of Mexico City used for the comparison in notebook 06).

The elevation models must be on the same grid, with a pixel small enough to separate buildings, and in a metric CRS
equivalent to the one of the project; otherwise reproject them first (notebook 02 checks it).

## Reproducibility

Notebook 06 puts the values obtained next to the values reported in the chapter for Mexico City. The evaluation functions
were checked against the scripts used for the chapter on a synthetic test case, with identical pixel counts, footprint
statistics, objects and pairs. Footprint preparation applies the repair of invalid geometries before taking the interior
point in every database, so the number of footprints can differ by a handful from the chapter.

## Data licences

The repository contains code only. Each dataset keeps its own licence: OpenStreetMap © OpenStreetMap contributors
(ODbL 1.0); Microsoft Global ML Building Footprints (CDLA Permissive 2.0); Google Open Buildings (CC BY 4.0 and
ODbL 1.0); Overture Maps buildings (ODbL 1.0); GlobalBuildingAtlas (ODbL part and CC BY-NC 4.0 part); INEGI products
under INEGI's terms of free use.

## Licence and citation

Code released under the MIT licence ([LICENSE](LICENSE)). If you use it, please cite the chapter ([CITATION.cff](CITATION.cff)).

## References

- Okyere, F., Lu, M., and Brunn, A. (2025). Evaluating the quality of open building datasets for mapping urban
  inequality: A comparative analysis across 5 cities. arXiv:2508.12872. https://doi.org/10.48550/arXiv.2508.12872
- Rutzinger, M., Rottensteiner, F., and Pfeifer, N. (2009). A comparison of evaluation techniques for building
  extraction from airborne laser scanning. *IEEE Journal of Selected Topics in Applied Earth Observations and Remote
  Sensing, 2*(1), 11–20. https://doi.org/10.1109/JSTARS.2009.2012488
- Weidner, U., and Förstner, W. (1995). Towards automatic building extraction from high-resolution digital elevation
  models. *ISPRS Journal of Photogrammetry and Remote Sensing, 50*(4), 38–49. https://doi.org/10.1016/0924-2716(95)98236-S
