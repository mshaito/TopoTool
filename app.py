"""TopoTool Streamlit interface. Run with: streamlit run app.py."""
import io, tempfile, zipfile, json, math
from pathlib import Path
import streamlit as st
import folium
import requests
import streamlit.components.v1 as components
from folium.plugins import Draw
from streamlit_folium import st_folium
import matplotlib.pyplot as plt
from topography import analyze
from buildings import fetch
from s2sphere import RegionCoverer, LatLngRect, LatLng
from visualization import figure,map_view

st.set_page_config(page_title='TopoTool',page_icon='⛰️',layout='wide')
st.title('TopoTool')
st.caption('Interactive topographic and drainage analysis | v1.1.9')
st.markdown("Developed by **[Mohammad Shaito, PhD](https://sites.google.com/view/mohammad-shaito/)**")
st.markdown('Original scientific tool: Qianjin Zheng, Shihab Uddin, and Adnan Rajib, H2I Lab, The University of Texas at Arlington. [Original notebook](https://colab.research.google.com/drive/1l49JdAnbipAGLR-SciXWJMYgNjwQYFnA).')
# Show sidebar guidance on narrow screens without cluttering desktop layouts.
st.markdown("""
<style>
.topotool-mobile-help { display: none; }
@media (max-width: 768px) {
    .topotool-mobile-help {
        display: block;
        border: 1px solid currentColor;
        border-radius: 0.5rem;
        padding: 0.75rem 1rem;
        margin-bottom: 1rem;
    }
}
</style>
<div class="topotool-mobile-help" role="note">
ℹ️ Tap the arrow (›) in the upper-left corner to open
<strong>Analysis settings</strong> and customize your study area and building footprint options.
</div>
""", unsafe_allow_html=True)

with st.expander('ℹ️ About and how to use TopoTool'):
    st.write('Select a small rectangle, choose optional building data, then run the analysis. DEM shows elevation; slope shows steepness; flow accumulation shows contributing cells; TWI estimates relative terrain wetness potential. High TWI is not a flood prediction or proof of suitability for construction. SRTM coverage is approximately 60° N to 56° S. Drainage entering the selected area from outside is not modeled.')
    st.write('On a small screen, open the sidebar using the arrow at the top left if it is collapsed.')
with st.sidebar:
    st.header('Analysis settings')
    method=st.radio('Select study area using',['Map rectangle','Enter coordinates manually'], key='selection_method_v115',
        help='Map rectangle: draw a study area on the map. Manual coordinates: enter four boundaries, initially centered on your browser location when available. Switching methods resets the study area.')
    source=st.selectbox('Building footprint overlay (optional)',['Automatic (recommended)','None','United States','Google Open Buildings'],
        help='Automatic checks available US and Google datasets. United States selects US footprints; Google Open Buildings selects Google coverage; None skips buildings. Terrain calculations do not require buildings.')
    st.caption('Building downloads can take several minutes and coverage is not universal.')
    st.markdown('[SRTM](https://doi.org/10.5066/F7PR7TFT) · [US buildings](https://doi.org/10.1038/s41597-020-0542-3) · [Open Buildings](https://sites.research.google/open-buildings/)')
# Keep the selection across Streamlit reruns. The map uses an explicit pixel
# height in both Folium and its Streamlit component to avoid percentage sizing.
# Location navigation is separate from the rectangle used for analysis.
# Search requests are sent only when the user submits the form.
@st.cache_data(ttl=86400, show_spinner=False)
def find_places(query):
    # Try the primary geocoder first, then an independent fallback.
    # Both services are queried only on explicit submission, never on typing.
    errors = []
    try:
        response = requests.get('https://nominatim.openstreetmap.org/search',
            params={'q': query, 'format': 'jsonv2', 'limit': 5, 'accept-language': 'en'},
            headers={'User-Agent': 'TopoTool-Streamlit/1.1.4 (https://sites.google.com/view/mohammad-shaito/)'}, timeout=8)
        response.raise_for_status()
        results = response.json()
        if results:
            return results
    except (requests.RequestException, ValueError) as exc:
        errors.append(type(exc).__name__)
    try:
        response = requests.get('https://photon.komoot.io/api/',
            params={'q': query, 'limit': 5, 'lang': 'en'},
            headers={'User-Agent': 'TopoTool-Streamlit/1.1.4'}, timeout=10)
        response.raise_for_status()
        results = []
        for feature in response.json().get('features', []):
            props = feature['properties']
            lon, lat = feature['geometry']['coordinates'][:2]
            label = ', '.join(dict.fromkeys(str(props[k]) for k in ('name', 'city', 'state', 'country') if props.get(k)))
            results.append({'lat': lat, 'lon': lon, 'display_name': label or query,
                            'addresstype': props.get('type', ''), 'provider': 'Photon'})
        return results
    except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
        errors.append(type(exc).__name__)
        raise requests.RequestException('Location providers unavailable: ' + ', '.join(errors)) from exc


def navigate(lat, lon, zoom):
    # A new map key clears the old rectangle when navigating elsewhere.
    st.session_state['map_center'] = [lat, lon]
    st.session_state['map_zoom'] = zoom
    st.session_state['map_revision'] = st.session_state.get('map_revision', 0) + 1
    st.session_state['map_bounds'] = None
    st.session_state['shared_bounds'] = None
    st.session_state['map_has_drawings'] = False
    st.session_state['location_marker'] = [lat, lon]


# Browser location is kept separately from searched locations and study areas.
# Switching methods starts a fresh study area, never reuses an old rectangle.
def local_bounds(lat, lon):
    dy = 0.5 / 111.195
    dx = 0.5 / (111.195 * max(math.cos(math.radians(lat)), 1e-9))
    if not (-56 <= lat-dy < lat+dy <= 60 and -180 <= lon-dx < lon+dx <= 180 and dx*2 <= .25):
        return (None,)*4
    return tuple(round(v, 6) for v in (lon-dx, lat-dy, lon+dx, lat+dy))

labels = ['West','South','East','North']
previous_method = st.session_state.get('previous_method_v115')
mode_changed = previous_method != method
st.session_state['previous_method_v115'] = method
if mode_changed:
    # A new widget generation prevents stale frontend values from being reused.
    st.session_state['coordinate_revision'] = st.session_state.get('coordinate_revision', 0) + 1
    st.session_state.pop('result', None)
    st.session_state.pop('places', None)
    st.session_state['map_bounds'] = None
    st.session_state['shared_bounds'] = None
    st.session_state['map_has_drawings'] = False
    st.session_state['map_revision'] = st.session_state.get('map_revision', 0) + 1
    home = st.session_state.get('home_location')
    if home:
        navigate(*home, 13)
    else:
        st.session_state.pop('location_marker', None)
        st.session_state['map_center'] = [0, 0]
        st.session_state['map_zoom'] = 2
    st.session_state['coordinate_defaults'] = local_bounds(*home) if home and method != 'Map rectangle' else (None,)*4

st.subheader('1. Select a location' if method == 'Map rectangle' else 'Use your current location')
# Native help beside the custom browser location control.
st.caption('Use my location: allow browser location access to center the map or initialize manual coordinates.', help='Location is obtained from your browser, not the server. You may deny permission and select an area manually.')
location_component = components.declare_component('topotool_location', path=str(Path(__file__).parent / 'geolocation'))
location = location_component(key='browser_location', default=None, auto_request=True)
if location and location.get('request') != st.session_state.get('location_request'):
    st.session_state['location_request'] = location['request']
    if 'lat' in location and 'lon' in location:
        home = (float(location['lat']), float(location['lon']))
        st.session_state['home_location'] = home
        navigate(*home, 13)
        st.session_state.pop('result', None)
        if method != 'Map rectangle':
            st.session_state['coordinate_revision'] = st.session_state.get('coordinate_revision', 0) + 1
            st.session_state['coordinate_defaults'] = local_bounds(*home)
if method == 'Map rectangle':
    st.write('Search for a city or country, use your current location, or navigate directly on the map.')
    with st.form('place_search'):
        query = st.text_input('Find a city or country', placeholder='Houston or Lebanon', help='Enter a city or country name in English. Searching navigates the map without selecting a study area.')
        search = st.form_submit_button('Search', help='Find matching locations for the entered name.')
    if search and query.strip():
        st.session_state['places'] = []
        try:
            st.session_state['places'] = find_places(query.strip())
            if st.session_state['places']:
                place = st.session_state['places'][0]
                navigate(float(place['lat']), float(place['lon']), 6 if place.get('addresstype') == 'country' else 12)
                st.session_state.pop('place_choice', None)
            else:
                st.warning('No matching locations. Try a city and country name.')
        except requests.RequestException:
            st.warning('Location search is temporarily unavailable. Navigate on the map or enter coordinates.')
    places = st.session_state.get('places', [])
    if places:
        choice = st.selectbox('Choose a matching location', range(len(places)),
                              format_func=lambda i: places[i]['display_name'], key='place_choice', help='Choose the matching city or country from the search results.')
        if st.button('Go to location', help='Center the map on the selected search result.'):
            place = places[choice]
            zoom = 6 if place.get('addresstype') == 'country' else 12
            navigate(float(place['lat']), float(place['lon']), zoom)
        st.caption('Search via Nominatim or Photon. Data © OpenStreetMap contributors. Search centers the map; it does not select an analysis area.')

st.subheader('2. Select a study area' if method == 'Map rectangle' else '1. Enter study area coordinates')

bounds = None
if method == 'Map rectangle':
    st.caption('ℹ️ Zoom to your location, click the rectangle tool on the left, then drag to select a small area. Use the trash tool to clear it.')
    m = folium.Map(location=st.session_state.get('map_center', [0, 0]), zoom_start=st.session_state.get('map_zoom', 2), height=450, width='100%')
    if 'location_marker' in st.session_state:
        folium.Marker(st.session_state['location_marker'], tooltip='Selected location').add_to(m)
    Draw(export=False, draw_options={'rectangle': True, 'polygon': False,
         'circle': False, 'circlemarker': False, 'marker': False, 'polyline': False},
         edit_options={'edit': False}).add_to(m)
    if st.button('Clear study area', help='Remove the selected rectangle without choosing a new location.'):
        st.session_state['map_bounds'] = None
        st.session_state['shared_bounds'] = None
        st.session_state['map_has_drawings'] = False
        st.session_state['map_revision'] = st.session_state.get('map_revision', 0) + 1
        st.rerun()
    if mode_changed:
        st.session_state['map_has_drawings'] = False
        st.session_state['map_revision'] = st.session_state.get('map_revision', 0) + 1
    if st.session_state.get('map_bounds') and not st.session_state.get('map_has_drawings', False):
        w,s,e,n = st.session_state['map_bounds']
        folium.Rectangle([[s,w],[n,e]], color='blue', fill=True, fill_opacity=.12).add_to(m)
    selection = st_folium(m, height=450, use_container_width=True,
                          key=f"study_area_map_{st.session_state.get('map_revision', 0)}", returned_objects=['all_drawings'])
    # An empty drawing list means the user cleared the selection.
    drawings = selection.get('all_drawings')
    if drawings or (drawings == [] and st.session_state.get('map_has_drawings', False) and not mode_changed):
        st.session_state['map_has_drawings'] = bool(drawings)
        st.session_state['map_bounds'] = None
        if drawings:
            points = drawings[-1]['geometry']['coordinates'][0]
            st.session_state['map_bounds'] = (min(p[0] for p in points), min(p[1] for p in points),
                                              max(p[0] for p in points), max(p[1] for p in points))
    bounds = st.session_state.get('map_bounds')
    st.session_state['shared_bounds'] = bounds
else:
    st.caption('ℹ️ Enter the western, southern, eastern and northern boundaries in decimal degrees.')
    labels = ['West','South','East','North']
    st.info('**Default study area:** Approximately 1 km² (1 km × 1 km), centered on your current location when available. You can edit the coordinates to select another area.')
    cols = st.columns(4)
    # Explicit defaults and fresh widget keys are shared by the preview and analysis.
    defaults = st.session_state.get('coordinate_defaults', (None,)*4)
    revision = st.session_state.get('coordinate_revision', 0)
    # Contextual help explains each geographic boundary independently.
    coordinate_help = {
        'West': 'Western longitude in decimal degrees. Negative values are west of Greenwich.',
        'South': 'Southern latitude in decimal degrees. Negative values are south of the equator.',
        'East': 'Eastern longitude in decimal degrees. Must be greater than West.',
        'North': 'Northern latitude in decimal degrees. Must be greater than South.',
    }
    values = tuple(c.number_input(label, value=default, format='%.6f',
                    key=f'coordinate_v115_{revision}_{label}', help=coordinate_help[label])
                   for c, label, default in zip(cols, labels, defaults))
    bounds = values if all(v is not None for v in values) else None
    st.session_state['shared_bounds'] = bounds
    if bounds and -180 <= bounds[0] < bounds[2] <= 180 and -90 <= bounds[1] < bounds[3] <= 90:
        w,s,e,n = bounds
        preview = folium.Map(location=[(s+n)/2,(w+e)/2], zoom_start=12)
        folium.Rectangle([[s,w],[n,e]], color='blue', fill=True, fill_opacity=.12).add_to(preview)
        preview.fit_bounds([[s,w],[n,e]])
        st_folium(preview, height=320, use_container_width=True, returned_objects=[], key='coordinate_preview_'+str(bounds))

# Validate before downloading any terrain or building data.
@st.cache_data(ttl=3600, show_spinner=False)
def google_tile_status(bounds):
    """HEAD checks only: a tile can exist without buildings in the rectangle."""
    w,s,e,n = bounds
    cover = RegionCoverer(); cover.min_level = cover.max_level = 6
    rect = LatLngRect.from_point_pair(LatLng.from_degrees(s,w), LatLng.from_degrees(n,e))
    codes = []
    for cell in cover.get_covering(rect):
        url = f'https://storage.googleapis.com/open-buildings-data/v3/polygons_s2_level_6_gzip_no_header/{cell.to_token()}_buildings.csv.gz'
        try:
            codes.append(requests.head(url, timeout=8, allow_redirects=True).status_code)
        except requests.RequestException:
            codes.append(0)
    if codes and all(c == 404 for c in codes): return 'missing'
    if codes and any(c == 200 for c in codes): return 'possible'
    return 'unknown'

@st.cache_data(ttl=86400, show_spinner=False)
def us_coverage(bounds):
    """Check the original county boundaries and indexed download names.
    A broad geographic filter avoids downloading the county index for Beirut,
    Egypt, etc. The filter alone never confirms US coverage.
    """
    w,s,e,n = bounds
    regions = [(-125,24,-66,50),(-180,51,-129,72),(172,51,180,72),(-161,18,-154,23),(-68,17,-64,19), (144,13,146,21),(-171,-15,-168,-10)]
    if not any(w < x2 and e > x1 and s < y2 and n > y1 for x1,y1,x2,y2 in regions):
        return 'missing'
    try:
        import gdown, shutil, geopandas as gpd, pandas as pd
        from shapely.geometry import box
        with tempfile.TemporaryDirectory() as folder:
            archive = Path(folder)/'svi.zip'
            gdown.download(id='1fyp6k1kER9lnPvZuvNNGY-lCPle2noGt', output=str(archive), quiet=True)
            shutil.unpack_archive(archive, folder)
            counties = gpd.read_file(next(Path(folder).rglob('SVI_2020.shp'))).to_crs(4326)
            counties = counties[counties.intersects(box(*bounds))]
            index = pd.read_csv(Path(__file__).with_name('us_counties.csv'))
            for state, county in counties[['STATE','COUNTY']].drop_duplicates().itertuples(index=False,name=None):
                key = county.replace(' ','').replace('.','')
                if ((index.State == state) & (index.County == key)).any():
                    return 'possible'
            return 'missing'
    except Exception:
        return 'unknown'

valid = False
area = 0
run_source = source
if bounds:
    w,s,e,n = bounds
    area = 6371.0088**2 * abs(math.radians(e-w) * (math.sin(math.radians(n))-math.sin(math.radians(s))))
    c1,c2,c3 = st.columns(3)
    c1.metric('Study area (approx.)', f'{area:,.2f} km²', help='Approximate surface area of the selected geographic rectangle.')
    c2.metric('DEM resolution','30 m', help='Nominal terrain raster cell size: 30 meters by 30 meters.')
    c3.metric('Estimated cells',f'{area/0.0009:,.0f}', help='Approximate number of 30 m raster cells; actual count may differ after projection and clipping.')
    st.caption(f'West: {w:.6f} | East: {e:.6f} | South: {s:.6f} | North: {n:.6f}')
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        st.error('Invalid coordinates. Check boundary order and geographic ranges.')
    elif e-w > .25 or n-s > .25:
        st.error('Study area too large. Zoom in and draw a rectangle no wider or taller than 0.25°.')
    elif e-w < .002 or n-s < .002:
        st.error('Study area too small. Each side must be at least 0.002°.')
    elif not (-56 <= s < n <= 60):
        st.error('Outside the supported SRTM latitude range (56° S to 60° N).')
    else:
        valid = True
        st.success('Study area dimensions supported. Terrain analysis can be attempted.')
        st.caption('Elevation coverage is estimated from latitude; actual valid DEM cells are verified during download.')
        if area > 100: st.warning('Large study area: processing and exports may take several minutes.')
        # Automatic mode prefers the original US county dataset when indexed.
        if source in ('Automatic (recommended)', 'United States'):
            with st.spinner('Checking US county coverage…'):
                us_status = us_coverage(bounds)
            if source == 'Automatic (recommended)':
                run_source = 'United States' if us_status == 'possible' else 'Google Open Buildings'
                if us_status == 'unknown':
                    st.warning('US coverage could not be verified; checking Google instead.')
            elif us_status == 'missing':
                st.warning('No indexed US county coverage found. Terrain analysis only.')
                run_source = 'None'
            elif us_status == 'unknown':
                st.warning('US coverage could not be verified. Retrieval may fail.')
        if run_source == 'United States' and us_status == 'possible':
            st.info('Indexed US county coverage found. Local footprints are verified during retrieval.')
        if run_source == 'Google Open Buildings':
            with st.spinner('Checking building dataset tiles…'):
                status = google_tile_status(bounds)
            if status == 'missing':
                st.info('Optional building overlay unavailable: no Google Open Buildings tiles found. Terrain analysis is unaffected.')
                run_source = 'None'
            elif status == 'possible':
                st.info('Google building tiles found. Footprints within your exact rectangle are not yet confirmed.')
            else:
                st.warning('Building coverage could not be verified. You may continue with terrain only.')
        if run_source != 'None':
            if st.checkbox('Run terrain only (skip building download)', key='skip_buildings', help='Skip optional building downloads while retaining elevation, slope, flow accumulation and TWI.'):
                run_source = 'None'
        if source == 'None':
            st.caption('Building footprints: Not requested.')
else:
    # Show instructions for the active selection method only.
    if method == 'Map rectangle':
        st.info('Select the rectangle tool (■) on the left side of the map, then draw a rectangle to define your study area.')
    else:
        st.info('Enter all four geographic boundaries: West, South, East and North.')

label = 'Run terrain analysis only' if run_source == 'None' else 'Run topographic analysis'
if st.button(label,type='primary',disabled=not valid, help='Generate elevation, slope, flow accumulation and TWI for the valid study area, with optional building footprints when available.'):
    st.session_state.pop('result',None)
    if valid:
        try:
            with st.status('Processing study area…', expanded=True) as progress:
                with tempfile.TemporaryDirectory() as tmp:
                    progress.write('Downloading elevation and calculating terrain layers…')
                    paths=analyze(bounds,tmp); buildings=None; warning=None
                    if run_source!='None':
                        progress.write('Retrieving building footprints…')
                        try:
                            buildings=fetch(bounds,run_source,tmp)
                            if buildings.empty: warning='No building footprints returned for this area.'
                        except Exception as exc: warning=f'Building download failed: {exc}. Terrain results are still available.'
                    progress.write('Preparing maps and downloadable files…')
                    fig=figure(paths); pdf=io.BytesIO(); fig.savefig(pdf,format='pdf'); plt.close(fig)
                    # Keep results as bytes, so temporary files can be removed safely.
                    html=map_view(paths,bounds,buildings).get_root().render()
                    archive=io.BytesIO()
                    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
                        for p in paths.values(): z.write(p,p.name)
                        z.writestr('Figures.pdf',pdf.getvalue()); z.writestr('Map.html',html)
                        z.writestr('metadata.json',json.dumps({'bounds':bounds,'building_source':run_source,'requested_building_source':source,'building_warning':warning,'method':'UTM 30 m, D8, slope floor 0.1 degree'},indent=2))
                        if buildings is not None and len(buildings): z.writestr('buildings.geojson',buildings.to_json())
                    st.session_state.result=dict(html=html,pdf=pdf.getvalue(),zip=archive.getvalue(),warning=warning,bounds=bounds,source=source,run_source=run_source,rasters={k:p.read_bytes() for k,p in paths.items()})
        except Exception as exc: st.error(f'Analysis failed: {exc}')
if 'result' in st.session_state:
    r=st.session_state.result
    if not valid or bounds != r['bounds'] or source != r.get('source') or run_source != r.get('run_source'):
        # Do not request another analysis until the new study area is valid.
        if valid:
            st.info('Study area or dataset changed. Run analysis again to display updated results.')
        st.stop()
    st.subheader('3. Explore results' if method == 'Map rectangle' else '2. Explore results'); st.caption(f'Results for {r["bounds"]}. Use the layer selector to switch maps; see PDF for color scales.')
    if r['warning']: st.warning(r['warning'])
    st.components.v1.html(r['html'],height=600,scrolling=True)
    st.subheader('4. Download results' if method == 'Map rectangle' else '3. Download results')
    st.download_button('All results (ZIP)',r['zip'],'TopoTool_results.zip','application/zip', help='Download the complete results archive, including maps, rasters and available building data.')
    st.download_button('Four-panel figure (PDF)',r['pdf'],'Figures.pdf','application/pdf', help='Download the four terrain maps with their color scales as a PDF.')
    for name,data in r['rasters'].items(): st.download_button(f'{name} (GeoTIFF)',data,name+'.tif','image/tiff', help='Download this georeferenced terrain raster for use in GIS software.')
