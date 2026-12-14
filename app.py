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
st.caption('Interactive topographic and drainage analysis')
st.markdown("Developed by **[Mohammad Shaito, PhD](https://sites.google.com/view/mohammad-shaito/)**")
st.markdown('Original scientific tool: Qianjin Zheng, Shihab Uddin, and Adnan Rajib, H2I Lab, The University of Texas at Arlington. [Original notebook](https://colab.research.google.com/drive/1l49JdAnbipAGLR-SciXWJMYgNjwQYFnA).')
with st.expander('About and how to use TopoTool'):
    st.write('Select a small rectangle, choose optional building data, then run the analysis. DEM shows elevation; slope shows steepness; flow accumulation shows contributing cells; TWI estimates relative terrain wetness potential. High TWI is not a flood prediction or proof of suitability for construction. SRTM coverage is approximately 60° N to 56° S. Drainage entering the selected area from outside is not modeled.')
    st.write('On a small screen, open the sidebar using the arrow at the top left if it is collapsed.')
with st.sidebar:
    st.header('Analysis settings')
    method=st.radio('Select study area using',['Map rectangle','Enter coordinates manually'])
    source=st.selectbox('Building footprint dataset',['Automatic (recommended)','None','United States','Google Open Buildings'])
    st.caption('Building downloads can take several minutes and coverage is not universal.')
    st.markdown('[SRTM](https://doi.org/10.5066/F7PR7TFT) · [US buildings](https://doi.org/10.1038/s41597-020-0542-3) · [Open Buildings](https://sites.research.google/open-buildings/)')
# Keep the selection across Streamlit reruns. The map uses an explicit pixel
# height in both Folium and its Streamlit component to avoid percentage sizing.
default = (-97.157593, 32.639579, -96.992798, 32.767849)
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
            headers={'User-Agent': 'TopoTool-Streamlit/1.1.2 (https://sites.google.com/view/mohammad-shaito/)'}, timeout=8)
        response.raise_for_status()
        results = response.json()
        if results:
            return results
    except (requests.RequestException, ValueError) as exc:
        errors.append(type(exc).__name__)
    try:
        response = requests.get('https://photon.komoot.io/api/',
            params={'q': query, 'limit': 5, 'lang': 'en'},
            headers={'User-Agent': 'TopoTool-Streamlit/1.1.2'}, timeout=10)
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
    st.session_state['location_marker'] = [lat, lon]


# Location navigation is only relevant when drawing on the map.
if method == 'Map rectangle':
    st.subheader('1. Select a location')
    st.write('Search for a city or country by its English name, use your current location, or navigate directly on the map.')
    location_component = components.declare_component('topotool_location', path=str(Path(__file__).parent / 'geolocation'))
    location = location_component(key='browser_location', default=None)
    if location and location.get('request') != st.session_state.get('location_request'):
        st.session_state['location_request'] = location['request']
        navigate(float(location['lat']), float(location['lon']), 13)
    with st.form('place_search'):
        query = st.text_input('Find a city or country', placeholder='Houston or Lebanon')
        search = st.form_submit_button('Search')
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
                              format_func=lambda i: places[i]['display_name'], key='place_choice')
        if st.button('Go to location'):
            place = places[choice]
            zoom = 6 if place.get('addresstype') == 'country' else 12
            navigate(float(place['lat']), float(place['lon']), zoom)
        st.caption('Search via Nominatim or Photon. Data © OpenStreetMap contributors. Search centers the map; it does not select an analysis area.')

st.subheader('2. Select a study area' if method == 'Map rectangle' else '1. Enter study area coordinates')

bounds = None
if method == 'Map rectangle':
    st.caption('Zoom to your location, click the rectangle tool on the left, then drag to select a small area. Use the trash tool to clear it.')
    m = folium.Map(location=st.session_state.get('map_center', [32.70, -97.07]), zoom_start=st.session_state.get('map_zoom', 11), height=450, width='100%')
    if 'location_marker' in st.session_state:
        folium.Marker(st.session_state['location_marker'], tooltip='Selected location').add_to(m)
    Draw(export=False, draw_options={'rectangle': True, 'polygon': False,
         'circle': False, 'circlemarker': False, 'marker': False, 'polyline': False},
         edit_options={'edit': False}).add_to(m)
    if st.button('Clear study area'):
        st.session_state['map_bounds'] = None
        st.session_state['map_revision'] = st.session_state.get('map_revision', 0) + 1
        st.rerun()
    selection = st_folium(m, height=450, use_container_width=True,
                          key=f"study_area_map_{st.session_state.get('map_revision', 0)}", returned_objects=['all_drawings'])
    # An empty drawing list means the user cleared the selection.
    drawings = selection.get('all_drawings')
    if drawings is not None:
        st.session_state['map_bounds'] = None
        if drawings:
            points = drawings[-1]['geometry']['coordinates'][0]
            st.session_state['map_bounds'] = (min(p[0] for p in points), min(p[1] for p in points),
                                              max(p[0] for p in points), max(p[1] for p in points))
    bounds = st.session_state.get('map_bounds')
    # Copy drawn boundaries into the manual inputs before those widgets exist.
    if bounds:
        for name, value in zip(['West','South','East','North'], bounds):
            st.session_state['coord_'+name] = value
        st.session_state['last_drawn_bounds'] = bounds
else:
    st.caption('Enter the western, southern, eastern and northern boundaries in decimal degrees.')
    if 'coord_West' not in st.session_state:
        for name, value in zip(['West','South','East','North'], st.session_state.get('last_drawn_bounds', default)):
            st.session_state['coord_'+name] = value
    cols = st.columns(4)
    bounds = tuple(c.number_input(label, format='%.6f', key='coord_'+label)
                   for c, label, value in zip(cols, ['West','South','East','North'], default))

    w,s,e,n = bounds
    if -180 <= w < e <= 180 and -90 <= s < n <= 90:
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
    c1.metric('Study area (approx.)', f'{area:,.2f} km²')
    c2.metric('DEM resolution','30 m')
    c3.metric('Estimated cells',f'{area/0.0009:,.0f}')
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
                st.warning('No Google Open Buildings tiles found for this area. Terrain analysis only.')
                run_source = 'None'
            elif status == 'possible':
                st.info('Google building tiles found. Footprints within your exact rectangle are not yet confirmed.')
            else:
                st.warning('Building coverage could not be verified. You may continue with terrain only.')
        if run_source != 'None':
            if st.checkbox('Run terrain only (skip building download)', key='skip_buildings'):
                run_source = 'None'
        if source == 'None':
            st.caption('Building footprints: Not requested.')
else:
    st.info('Draw a rectangle or select Coordinates in the sidebar.')

label = 'Run terrain analysis only' if run_source == 'None' else 'Run topographic analysis'
if st.button(label,type='primary',disabled=not valid):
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
        st.info('Study area or dataset changed. Run analysis again to display updated results.')
        st.stop()
    st.subheader('3. Explore results' if method == 'Map rectangle' else '2. Explore results'); st.caption(f'Results for {r["bounds"]}. Use the layer selector to switch maps; see PDF for color scales.')
    if r['warning']: st.warning(r['warning'])
    st.components.v1.html(r['html'],height=600,scrolling=True)
    st.subheader('4. Download results' if method == 'Map rectangle' else '3. Download results')
    st.download_button('All results (ZIP)',r['zip'],'TopoTool_results.zip','application/zip')
    st.download_button('Four-panel figure (PDF)',r['pdf'],'Figures.pdf','application/pdf')
    for name,data in r['rasters'].items(): st.download_button(f'{name} (GeoTIFF)',data,name+'.tif','image/tiff')
