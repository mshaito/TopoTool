# TopoTool v1.1.7

**An interactive web application for terrain analysis and stormwater research**

Streamlit adaptation developed by [Mohammad Shaito, PhD](https://sites.google.com/view/mohammad-shaito/).

Original TopoTool developed by Qianjin Zheng, Shihab Uddin and Adnan Rajib, Hydrology and Hydroinformatics Innovation (H2I) Laboratory, The University of Texas at Arlington.

[Original Google Colab notebook](https://colab.research.google.com/drive/1l49JdAnbipAGLR-SciXWJMYgNjwQYFnA) | [Streamlit documentation](https://docs.streamlit.io/)

## 1. What is TopoTool?

TopoTool helps researchers, students, hydrologists, civil engineers and environmental scientists investigate how terrain influences potential surface drainage and water accumulation. It retrieves Shuttle Radar Topography Mission (SRTM) elevation data for a selected study area and generates four spatial layers on a nominal 30 m grid. Optional building footprints provide additional context for examining the relationship between terrain and the built environment.

The Streamlit adaptation replaces manual notebook execution with an integrated web interface. Users do not need to write Python code to select an area, run the analysis, explore maps or download results.

Potential applications include preliminary stormwater retention site screening, drainage pathway exploration, terrain characterization, GIS-based research and hydrology education. TopoTool is a screening tool, not a hydraulic flood model or an engineering design approval system.

## 2. Scientific outputs

| Layer | Meaning | Units | Research use |
| --- | --- | --- | --- |
| Digital Elevation Model (DEM) | Elevation of the terrain surface represented by SRTM | m | Identify relative high and low areas |
| Slope | Steepness derived from elevation gradients | degrees | Examine terrain gradients |
| Flow accumulation | Number of grid cells contributing to a cell under D8 routing | cells | Explore potential drainage pathways |
| Topographic Wetness Index (TWI) | Relative tendency for topographic water accumulation | index (reported as dimensionless) | Screen potentially wetter terrain |
| Building footprints (optional) | Polygon geometries representing buildings | geographic coordinates | Examine built environment context |

Building footprints are an overlay only. They do not alter elevation, flow routing, slope or TWI.

## 3. How to use the application

1. Search for a city or country, use browser location (with permission), or navigate the map manually.
2. Draw a small rectangular study area or enter its west, south, east and north boundaries in decimal degrees. Coordinate mode can initialize an approximately 1 km² area around the current location when available.
3. Choose optional building data or terrain-only processing. Coverage checks are preliminary, not guarantees of local data availability.
4. Select **Run topographic analysis** or **Run terrain analysis only**.
5. Explore the interactive map using its layer selector. TWI is initially displayed. Consult the PDF for color scales and units.
6. Download the results ZIP, PDF or individual GeoTIFF files. Run again after changing the study area or dataset settings.

Each rectangle side must span 0.002 to 0.25 degrees, within supported SRTM latitudes (approximately 56° S to 60° N). The interface warns about areas exceeding 100 km²; the processing module also enforces a one-million-cell limit. Start with a small area, especially when retrieving building data.

## 4. Project structure

```text
TopoTool/
├── app.py                 # User interface and workflow coordinator
├── topography.py          # Scientific terrain processing
├── buildings.py           # Optional building footprint retrieval
├── visualization.py       # Maps and four-panel figures
├── geolocation/
│   └── index.html         # Browser location component
├── us_counties.csv        # US county-to-download URL index
├── requirements.txt       # Python software dependencies
├── packages.txt           # Linux system dependencies
└── README.md              # Project documentation
```

The four Python files are extensively commented for researchers who may not have a computer science background. A module is simply a Python file containing related instructions; a function is a named operation that accepts inputs and returns a result.

## 5. How the Python files work together

```mermaid
flowchart TD
    U[Researcher: location and settings] --> A[app.py: validate and coordinate]
    A --> T[topography.py: analyze]
    A -. Optional after terrain analysis .-> B[buildings.py: fetch]
    T --> R[Four GeoTIFF paths]
    B --> G[Building geometries]
    R --> A2[app.py: collect results]
    G -. If available .-> A2
    A2 --> V[visualization.py: figure and map_view]
    V --> A3[app.py: display and package]
    A2 --> A3
    A3 --> O[ZIP, PDF, HTML, GeoTIFF, optional GeoJSON]
```

`app.py` imports and calls the other three modules. They do not directly import one another. The terrain analysis runs first; optional building retrieval follows. The application passes the resulting raster paths and building geometries to the visualization functions, then packages the results for the researcher.

### 5.1 `app.py`: the user interface and coordinator

This is the entry point launched by Streamlit. It handles location search, browser geolocation, rectangle drawing, coordinate entry, validation, optional building coverage checks, progress messages, error handling and downloads. It stores the current selection and results in Streamlit session state (temporary information associated with a user's session).

The main workflow calls `analyze(bounds, tmp)` to create terrain rasters, optionally calls `fetch(bounds, run_source, tmp)` for buildings, and calls `figure(paths)` and `map_view(paths, bounds, buildings)` for visual outputs. It creates a ZIP archive and stores results in memory before temporary processing files are removed. Building download failures are reported without discarding successful terrain results.

**Modify this file** to change interface text, controls, location selection or export behavior.

### 5.2 `topography.py`: the scientific processing engine

Main function: `analyze(bounds, folder)`.

Inputs are the geographic study rectangle and a working directory. The function retrieves SRTM1 elevation, chooses a local Universal Transverse Mercator (UTM) coordinate system based on the rectangle midpoint, reprojects elevation onto a 30 m grid using bilinear resampling, and calculates the terrain layers. It uses Rasterio for geographic rasters, NumPy for numerical calculations and PySheds for drainage routing.

The returned dictionary maps the names DEM, Slope, Flow accumulation and TWI to their GeoTIFF file paths. All four share the same projected grid. Missing values are encoded as -9999 in the exported rasters.

**Modify this file** only when changing scientific methods, resolution, routing or numerical assumptions. Revalidate outputs after such changes.

### 5.3 `buildings.py`: optional building data retrieval

Main function: `fetch(bounds, source, folder)`.

For the United States source, the module retrieves county boundaries, identifies intersecting counties, looks up archive URLs in `us_counties.csv`, downloads shapefiles and clips building geometries to the study rectangle. The bundled index contains 3,108 entries from the original notebook.

For Google Open Buildings, it identifies level-6 S2 geographic tiles, downloads version-3 compressed CSV files, reads them in chunks and selects buildings using their reference-point coordinates. Unlike the US branch, this does not clip polygons to the rectangle; buildings whose reference points fall outside can be omitted.

The function returns a GeoPandas GeoDataFrame (a table with geographic geometries) in WGS84 coordinates, retaining geometry only. It may be empty. No explicit duplicate removal is performed.

**Modify this file** to add building data sources or change geographic filtering. Building data are not an input to the terrain calculations.

### 5.4 `visualization.py`: maps and figures

| Function | Responsibility |
| --- | --- |
| `read(path, geographic=False)` | Read a raster and its extent; optionally reproject to WGS84 for web display |
| `norm(name, data)` | Set color normalization, including logarithmic scaling for flow accumulation |
| `figure(paths)` | Generate a Matplotlib four-panel figure with axes and individual colorbars |
| `map_view(paths, bounds, buildings=None)` | Create a Folium interactive map with switchable terrain layers and optional building polygons |

The module uses local color ranges, so the same color may represent different numerical values in different study areas. Flow accumulation's logarithmic color scale does not change the underlying exported cell counts. Web display uses nearest-neighbor resampling; exported scientific rasters remain on the metric grid.

**Modify this file** to change colors, legends, figure layouts or map presentation.

### 5.5 Supporting files

`geolocation/index.html` supports browser location requests. `us_counties.csv` connects county names to building archive URLs. `requirements.txt` specifies Python dependencies, including pinned versions for most major libraries. `packages.txt` lists Linux system tools needed for elevation retrieval and processing. Keep these files with the Python modules when deploying.

## 6. Scientific methodology

### Elevation and projection

SRTM1 provides approximately one-arc-second elevation data. The application clips the source data to the selected rectangle and resamples them onto a local UTM grid with 30 m spacing. Resampling does not create new measured terrain detail.

### Slope

Slope is computed from the horizontal elevation gradients of the projected, unconditioned DEM:

`Slope (degrees) = arctan(sqrt((dz/dx)^2 + (dz/dy)^2)) × 180/π`

Both horizontal gradient directions use 30 m grid spacing.

### Flow direction and accumulation

PySheds fills pits and depressions and resolves flat areas on a separate routing surface. The D8 method assigns drainage to one of eight neighboring cells. Accumulation counts contributing cells, including the cell itself. Flow direction is an intermediate calculation, not a separate downloadable layer. Accumulation is not water discharge.

### Topographic Wetness Index

`TWI = ln(a / tan(beta))`

Here `a` is specific contributing area, approximated as the accumulated cell count multiplied by 30 m, and `beta` is the slope angle in radians. The implementation enforces at least one contributing cell and a minimum slope of 0.1 degrees to avoid division by zero. Negative TWI values are retained. Higher values indicate relative terrain wetness potential under the model assumptions, not measured soil moisture or flood probability.

### Differences from the original notebook

The adaptation uses a metric UTM grid instead of geographic DEM coordinates, finite-difference slope instead of GDAL slope, and a metric approximation of specific contributing area rather than degree-based cell width. It also addresses the original TWI invalid-value assignment issue and applies the documented slope floor. The original D8 conditioning sequence is retained. These are methodological changes, not a claim of numerical equivalence with the notebook.

## 7. Downloadable results

| File | Contents |
| --- | --- |
| `DEM.tif` | Projected elevation raster |
| `Slope.tif` | Slope raster in degrees |
| `Flow accumulation.tif` | Contributing cell counts |
| `TWI.tif` | Topographic Wetness Index |
| `Figures.pdf` | Four-panel terrain figure with colorbars |
| `Map.html` | Interactive map; online basemap and external resources may require internet |
| `metadata.json` | Bounds, requested and actual building source, building warning and method description |
| `buildings.geojson` | Building geometries, included only when nonempty footprints are retrieved |

The ZIP contains all available results. GeoTIFFs can be opened in GIS software such as [QGIS](https://qgis.org/). Retain the metadata with the rasters. It is a useful run record, but does not capture the complete software environment or source data checksums.

## 8. Installation and deployment

### Streamlit Community Cloud

Upload the complete project to a GitHub repository, preserving its directory structure. In [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud), select `app.py` as the entry point and Python 3.11. The deployment uses `requirements.txt` and `packages.txt`. Confirm redistribution permissions before making the repository public.

### Local Linux installation

Use Python 3.11. On Debian/Ubuntu, install the system packages and create an isolated Python environment:

```bash
sudo apt-get update
sudo apt-get install -y gdal-bin make curl unzip
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Run these commands from the project directory. Open the local URL printed by Streamlit. Other operating systems require equivalent system dependencies. Internet access is needed for remote data retrieval and online map services. No API key is expected for the public data sources used by this implementation.

## 9. Limitations and responsible research use

- SRTM coverage is not global at all latitudes; data availability and quality vary. The nominal grid spacing does not imply survey-grade accuracy.
- The rectangle truncates upstream drainage. Water entering from outside the selected area is not modeled; consider watershed boundaries and independent GIS analysis when interpreting accumulation.
- The model does not simulate rainfall, infiltration, drainage infrastructure, discharge, inundation depth or flood probability.
- Slope and TWI depend on projection, resampling, grid resolution, routing and the minimum slope assumption.
- Building coverage is incomplete and retrieval can fail or be slow. Tile existence does not establish that footprints occur in the exact study area.
- Local color scales limit direct visual comparisons across areas; use numerical rasters for quantitative comparisons.
- Validate the adapted calculations against the original notebook and independent terrain benchmarks before relying on results for research or engineering decisions. The documentation update does not establish end-to-end execution, source availability or scientific validation.

## 10. Data sources and technical references

- NASA Shuttle Radar Topography Mission (SRTM): [DOI 10.5066/F7PR7TFT](https://doi.org/10.5066/F7PR7TFT).
- Heris et al., US building footprint data: [DOI 10.1038/s41597-020-0542-3](https://doi.org/10.1038/s41597-020-0542-3).
- [Google Open Buildings](https://sites.research.google/open-buildings/).
- [PySheds](https://mattbartos.com/pysheds/), [Rasterio](https://rasterio.readthedocs.io/), [GeoPandas](https://geopandas.org/), [NumPy](https://numpy.org/doc/), [Matplotlib](https://matplotlib.org/stable/), [Folium](https://python-visualization.github.io/folium/latest/) and [Streamlit](https://docs.streamlit.io/).

## 11. Attribution and reproducibility

Credit the original TopoTool developers, Qianjin Zheng, Shihab Uddin and Adnan Rajib, and the H2I Laboratory at UT Arlington, as well as Mohammad Shaito for the Streamlit adaptation. Cite the underlying datasets when using results. Record the application version, study bounds, analysis settings, retrieval date and software environment in research records.

The original notebook license has not been established. Confirm permission before publicly redistributing the adapted code and county index; consult the respective data providers for dataset terms.

Original project contact: [adnan.rajib@uta.edu](mailto:adnan.rajib@uta.edu).
