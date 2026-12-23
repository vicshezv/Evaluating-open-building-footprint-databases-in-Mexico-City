# Evaluación de bases de datos abiertas de huellas de construcción en la Ciudad de México

*English version: [README.md](README.md)*

Código del capítulo *Evaluating open building footprint databases in Mexico City* (Vargas-Polania, Martínez-Ortega,
Cerón-Portuguez y Sánchez-Vega; Instituto Politécnico Nacional), ECORFAN Handbooks, RINOE Tasa Cero, 10.º aniversario.

El flujo mide cuánto del área construida capta cada base abierta de huellas de construcción y cuánto de lo que dibuja
es real. Se comparan cinco bases: OpenStreetMap, Microsoft Global ML Building Footprints, Google Open Buildings,
Overture Maps y GlobalBuildingAtlas. La referencia es independiente de todas ellas: el **modelo digital de superficie
normalizado**, nDSM = MDS − MDT, la altura sobre el suelo que se obtiene al restar un modelo de terreno a un modelo de
superficie. La Ciudad de México, con los modelos de 1.5 m del INEGI, es el ejemplo resuelto; los mismos cuadernos sirven
para cualquier ciudad que tenga un modelo de superficie y uno de terreno en la misma malla.

## El método en breve

1. **Preparar las huellas.** Todas las bases se recortan con la misma regla: una huella se conserva completa cuando su
   punto interior cae dentro del área de estudio. Todas las capas se proyectan a un CRS métrico (WGS 84 / UTM, elegido
   de forma automática).
2. **Referencia.** nDSM = MDS − MDT, hoja por hoja. Un píxel es *elevado* cuando nDSM ≥ 2.5 m (2.0 y 3.0 m como prueba
   de sensibilidad).
3. **Máscara de suelo construible.** Manzanas menos áreas verdes, deportivas y de agua, y menos la vegetación y el agua
   de OpenStreetMap; sin manzanas oficiales, el área de estudio menos esas capas.
4. **Evaluación por área.** Completitud, corrección y calidad (Rutzinger et al., 2009) con píxeles; consenso entre bases.
5. **Evaluación por objeto.** Los objetos de referencia son grupos conectados de píxeles elevados. Una huella *f* y un
   objeto *o* forman un par cuando área(f ∩ o) / área(f) > 0.5, y el IoU agrupado mide la coincidencia de forma (regla e
   IoU de Okyere et al., 2025, que usaron OpenStreetMap como referencia; aquí OpenStreetMap se evalúa como las demás).
6. **Resultados.** Comparación de las bases, sensibilidad, dónde gana cada base (hexágonos de 500 m de apotema y
   distritos), lo que ninguna base cubre y lo que se gana al combinar bases.

El cuaderno 00 explica los modelos de superficie y de terreno y presenta las fuentes de datos; el cuaderno 05 detalla
qué se toma del artículo guía y qué cambia.

## Estructura del repositorio

```
config.py            todos los parámetros: archivos, CRS, umbrales, capas de la máscara (el único archivo que se edita para otra ciudad)
footprint_eval.py    funciones que usan los cuadernos
notebooks/en/        los siete cuadernos en inglés
notebooks/es/        los mismos cuadernos en español
data/                insumos (no se incluyen; ver data/LEEME.md)
outputs/             lo escribe el código: intermediate/ (copias de trabajo, nDSM, archivos de evaluación) y tables/ (CSV)
```

## Instalación

```bash
conda env create -f environment.yml
conda activate footprints-cdmx
jupyter lab
```

## Cómo se corre

1. Descarga los datos y colócalos como se indica en [data/LEEME.md](data/LEEME.md) (también en el cuaderno 00).
2. Revisa `config.py`. Para la Ciudad de México no hay que cambiar nada.
3. Corre los cuadernos en orden, del `00` al `06`, en `notebooks/es` o en `notebooks/en`. Las dos versiones tienen el
   mismo código y escriben las mismas salidas (los nombres de las columnas de las tablas están en inglés en ambas).

Los cuadernos 04 y 05 son los pesados: algunas horas cada uno para toda la Ciudad de México en una computadora portátil.
Los dos tienen un parámetro `TEST_BLOCKS` para una prueba rápida y un parámetro `RUN` para leer resultados ya guardados
en lugar de volver a calcularlos.

## Aplicar el método a otra ciudad

Edita `config.py`:

- `STUDY_AREA` y `DISTRICT_FIELD`: límite de la ciudad y, si se quiere, la columna con el nombre de los distritos.
- `DSM_DIR`, `DTM_DIR`, `DSM_SUFFIX`, `DTM_SUFFIX`: las hojas de elevación y cómo se emparejan sus nombres.
- Las rutas de descarga de cada base, y `SOURCES` para dejar fuera una base que no cubra el área.
- `MASK_INCLUDE = None` si no hay manzanas oficiales; `MASK_EXCLUDE` conserva la vegetación y el agua de OpenStreetMap.
- `CHAPTER_VALUES = {}` (son los valores de la Ciudad de México con los que compara el cuaderno 06).

Los modelos de elevación deben estar en la misma malla, con un píxel lo bastante pequeño para separar edificios, y en
un CRS métrico equivalente al del proyecto; si no, hay que reproyectarlos antes (el cuaderno 02 lo revisa).

## Reproducibilidad

El cuaderno 06 pone los valores obtenidos junto a los que reporta el capítulo para la Ciudad de México. Las funciones de
evaluación se comprobaron contra los scripts que se usaron para el capítulo en un caso de prueba sintético, con conteos
de píxeles, estadísticas por huella, objetos y pares idénticos. La preparación de las huellas repara las geometrías
inválidas antes de tomar el punto interior en todas las bases, así que el número de huellas puede diferir en unas
cuantas respecto del capítulo.

## Licencias de los datos

El repositorio contiene solo código. Cada conjunto de datos conserva su licencia: OpenStreetMap © colaboradores de
OpenStreetMap (ODbL 1.0); Microsoft Global ML Building Footprints (CDLA Permissive 2.0); Google Open Buildings
(CC BY 4.0 y ODbL 1.0); Overture Maps buildings (ODbL 1.0); GlobalBuildingAtlas (una parte ODbL y otra CC BY-NC 4.0);
productos del INEGI bajo los términos de libre uso de la información del INEGI.

## Licencia y cita

Código publicado con la licencia MIT ([LICENSE](LICENSE)). Si lo usas, cita el capítulo ([CITATION.cff](CITATION.cff)).

## Referencias

- Okyere, F., Lu, M. y Brunn, A. (2025). Evaluating the quality of open building datasets for mapping urban inequality:
  A comparative analysis across 5 cities. arXiv:2508.12872. https://doi.org/10.48550/arXiv.2508.12872
- Rutzinger, M., Rottensteiner, F. y Pfeifer, N. (2009). A comparison of evaluation techniques for building extraction
  from airborne laser scanning. *IEEE Journal of Selected Topics in Applied Earth Observations and Remote Sensing, 2*(1),
  11–20. https://doi.org/10.1109/JSTARS.2009.2012488
- Weidner, U. y Förstner, W. (1995). Towards automatic building extraction from high-resolution digital elevation
  models. *ISPRS Journal of Photogrammetry and Remote Sensing, 50*(4), 38–49. https://doi.org/10.1016/0924-2716(95)98236-S
