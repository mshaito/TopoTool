"""TopoTool Streamlit interface. Run with: streamlit run app.py."""
import io, tempfile, zipfile, json, math
from pathlib import Path
import streamlit as st
import folium
from folium.plugins import Draw
from streamlit_folium import st_folium
import matplotlib.pyplot as plt
from topography import analyze
from buildings import fetch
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
    method=st.radio('Select study area using',['Map rectangle','Coordinates'])
    source=st.selectbox('Building footprint dataset',['None','United States','Google Open Buildings'])
    st.caption('Building downloads can take several minutes and coverage is not universal.')
    st.markdown('[SRTM](https://doi.org/10.5066/F7PR7TFT) · [US buildings](https://doi.org/10.1038/s41597-020-0542-3) · [Open Buildings](https://sites.research.google/open-buildings/)')
# Keep the selection across Streamlit reruns. The map uses an explicit pixel
# height in both Folium and its Streamlit component to avoid percentage sizing.
default = (-97.157593, 32.639579, -96.992798, 32.767849)
st.subheader('1. Select a study area')
bounds = None
if method == 'Map rectangle':
    st.caption('Zoom to your location, click the rectangle tool on the left, then drag to select a small area. Use the trash tool to clear it.')
    m = folium.Map(location=[32.70, -97.07], zoom_start=11, height=450, width='100%')
    Draw(export=False, draw_options={'rectangle': True, 'polygon': False,
         'circle': False, 'circlemarker': False, 'marker': False, 'polyline': False},
         edit_options={'edit': False}).add_to(m)
    selection = st_folium(m, height=450, use_container_width=True,
                          key='study_area_map_v2', returned_objects=['all_drawings'])
    # An empty drawing list means the user cleared the selection.
    drawings = selection.get('all_drawings')
    if drawings is not None:
        st.session_state['map_bounds'] = None
        if drawings:
            points = drawings[-1]['geometry']['coordinates'][0]
            st.session_state['map_bounds'] = (min(p[0] for p in points), min(p[1] for p in points),
                                              max(p[0] for p in points), max(p[1] for p in points))
    bounds = st.session_state.get('map_bounds')
else:
    st.caption('Enter the western, southern, eastern and northern boundaries in decimal degrees.')
    cols = st.columns(4)
    bounds = tuple(c.number_input(label, value=value, format='%.6f', key='coord_'+label)
                   for c, label, value in zip(cols, ['West','South','East','North'], default))

if bounds:
    w, s, e, n = bounds
    # Approximate spherical rectangle area in square kilometers.
    area = 6371.0088**2 * abs(math.radians(e-w) * (math.sin(math.radians(n))-math.sin(math.radians(s))))
    st.success('Study area selected')
    c1, c2 = st.columns(2)
    c1.metric('Study area (approx.)', f'{area:,.2f} km²')
    c2.metric('DEM resolution', '30 m')
    st.caption(f'West: {w:.6f} | East: {e:.6f} | South: {s:.6f} | North: {n:.6f}')
else:
    st.info('Draw a rectangle or select Coordinates in the sidebar.')

if st.button('Run topographic analysis',type='primary',disabled=bounds is None):
    st.session_state.pop('result',None)
    w,s,e,n=bounds
    if not (-180<=w<e<=180 and -56<=s<n<=60 and e-w<=.25 and n-s<=.25 and e-w>=.002 and n-s>=.002):
        st.error('Select a rectangle between 0.002° and 0.25° per side, within SRTM coverage.')
    else:
        try:
            with st.spinner('Downloading elevation and calculating terrain layers…'):
                with tempfile.TemporaryDirectory() as tmp:
                    paths=analyze(bounds,tmp); buildings=None; warning=None
                    if source!='None':
                        try:
                            buildings=fetch(bounds,source,tmp)
                            if buildings.empty: warning='No building footprints returned for this area.'
                        except Exception as exc: warning=f'Building download failed: {exc}. Terrain results are still available.'
                    fig=figure(paths); pdf=io.BytesIO(); fig.savefig(pdf,format='pdf'); plt.close(fig)
                    # Keep results as bytes, so temporary files can be removed safely.
                    html=map_view(paths,bounds,buildings).get_root().render()
                    archive=io.BytesIO()
                    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
                        for p in paths.values(): z.write(p,p.name)
                        z.writestr('Figures.pdf',pdf.getvalue()); z.writestr('Map.html',html)
                        z.writestr('metadata.json',json.dumps({'bounds':bounds,'building_source':source,'building_warning':warning,'method':'UTM 30 m, D8, slope floor 0.1 degree'},indent=2))
                        if buildings is not None and len(buildings): z.writestr('buildings.geojson',buildings.to_json())
                    st.session_state.result=dict(html=html,pdf=pdf.getvalue(),zip=archive.getvalue(),warning=warning,bounds=bounds,rasters={k:p.read_bytes() for k,p in paths.items()})
        except Exception as exc: st.error(f'Analysis failed: {exc}')
if 'result' in st.session_state:
    r=st.session_state.result
    st.subheader('2. Explore results'); st.caption(f'Results for {r["bounds"]}. Use the layer selector to switch maps; see PDF for color scales.')
    if r['warning']: st.warning(r['warning'])
    st.components.v1.html(r['html'],height=600,scrolling=True)
    st.subheader('3. Download results')
    st.download_button('All results (ZIP)',r['zip'],'TopoTool_results.zip','application/zip')
    st.download_button('Four-panel figure (PDF)',r['pdf'],'Figures.pdf','application/pdf')
    for name,data in r['rasters'].items(): st.download_button(f'{name} (GeoTIFF)',data,name+'.tif','image/tiff')
