# TopoTool Streamlit adaptation
Developed by [Mohammad Shaito, PhD](https://sites.google.com/view/mohammad-shaito/).
Original tool: Qianjin Zheng, Shihab Uddin, Adnan Rajib, H2I Lab, UT Arlington.
[Original notebook](https://colab.research.google.com/drive/1l49JdAnbipAGLR-SciXWJMYgNjwQYFnA).

## Deploy
Upload all files (including us_counties.csv and packages.txt) to a GitHub repository. On Streamlit Community Cloud select app.py and Python 3.11. For local Linux use Python 3.11, install system packages listed in packages.txt, then `pip install -r requirements.txt` and `streamlit run app.py`.

## Use
Draw a small rectangle or select Coordinates (the original notebook example is prefilled). Optionally choose building data. Run analysis, switch layers, and download GeoTIFFs, PDF, interactive HTML and optional GeoJSON in the ZIP. The US county index contains 3,108 entries extracted from the supplied notebook. Building data retrieval may be slow or unavailable. Google coverage is not worldwide. No API key is expected for public sources.

## Scientific changes and limitations
The original uses geographic DEM coordinates, GDAL slope, D8 and a TWI expression with degree-based cell width and an invalid-value assignment bug. This adaptation uses a local UTM 30 m grid, metric finite-difference slope, the original D8 conditioning sequence, specific contributing area (accumulated cells times 30 m), and a documented 0.1 degree slope floor. These are deliberate methodological changes, not numerical equivalence. Negative TWI values are retained. The study rectangle truncates upstream drainage; projection and resampling affect results. Building data are optional; US footprints use the notebook county archives and Google footprints use the notebook S2 tiles and centroid filtering. Map display is reprojected to WGS84. This is a screening/educational tool, not a hydraulic flood model. Validate against the original notebook and independent terrain benchmarks before research use. Source access, dependency installation and end-to-end execution have not been verified in the build environment. The original notebook license was not established; confirm permission before public redistribution of adapted code and county index.

## Sources
- SRTM: https://doi.org/10.5066/F7PR7TFT
- Heris et al.: https://doi.org/10.1038/s41597-020-0542-3
- Google Open Buildings: https://sites.research.google/open-buildings/
- PySheds: https://mattbartos.com/pysheds/
- Streamlit: https://docs.streamlit.io/

## Location and preflight update
Search or use browser location to center the map, then draw a rectangle. Clear study area removes the current drawing. Both coordinate and map selections are checked before analysis (0.002 to 0.25 degrees per side; SRTM latitude limits). Google tile existence is checked using cached HTTP HEAD requests; this is not proof of local building availability. US county availability and actual DEM data are verified during retrieval. Terrain-only processing is available. The 100 km² performance warning is advisory. Scientific algorithms and dependencies are unchanged.
