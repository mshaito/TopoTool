"""Map overlays and printable figures from terrain rasters."""
import numpy as np
import rasterio as rio
from rasterio.warp import calculate_default_transform,reproject,Resampling
import matplotlib.pyplot as plt
from matplotlib.colors import LogNorm,Normalize,LinearSegmentedColormap
import folium

COLORS={'DEM':LinearSegmentedColormap.from_list('dem',['#3333ff','#009900','#66cc66','#cc9966','#ffffff']), 'Slope':LinearSegmentedColormap.from_list('slope',['green','yellow','red']), 'Flow accumulation':plt.cm.cubehelix,'TWI':LinearSegmentedColormap.from_list('twi',['white','lightblue','blue'])}
UNITS={'DEM':'Elevation (m)','Slope':'Slope (degrees)','Flow accumulation':'Contributing cells (log scale)','TWI':'TWI (dimensionless)'}

def read(path, geographic=False):
    with rio.open(path) as src:
        data=src.read(1,masked=True).filled(np.nan)
        if not geographic: return data,src.bounds
        t,w,h=calculate_default_transform(src.crs,'EPSG:4326',src.width,src.height,*src.bounds)
        out=np.full((h,w),np.nan,dtype='float32')
        reproject(data,out,src_transform=src.transform,src_crs=src.crs,src_nodata=np.nan,dst_transform=t,dst_crs='EPSG:4326',dst_nodata=np.nan,resampling=Resampling.nearest)
        return out,rio.coords.BoundingBox(*rio.transform.array_bounds(h,w,t))

def norm(name,data):
    good=data[np.isfinite(data)]
    if not len(good): return Normalize(0,1)
    if name=='Flow accumulation': return LogNorm(1,max(1.01,float(good.max())))
    lo,hi=float(good.min()),float(good.max()); return Normalize(lo,max(lo+0.00001,hi))

def figure(paths):
    fig,axes=plt.subplots(2,2,figsize=(10,8),layout='constrained')
    for ax,(name,path) in zip(axes.flat,paths.items()):
        data,b=read(path); im=ax.imshow(data,cmap=COLORS[name],norm=norm(name,data),extent=[b.left,b.right,b.bottom,b.top]); ax.set_title(name); ax.set_xlabel('Easting (m)'); ax.set_ylabel('Northing (m)'); fig.colorbar(im,ax=ax,label=UNITS[name],shrink=.75)
    return fig

def map_view(paths,bounds,buildings=None):
    w,s,e,n=bounds; m=folium.Map(location=[(s+n)/2,(w+e)/2],tiles='CartoDB positron'); m.fit_bounds([[s,w],[n,e]])
    for name,path in paths.items():
        data,b=read(path,True); rgba=COLORS[name](norm(name,data)(data)); rgba[~np.isfinite(data),3]=0
        folium.raster_layers.ImageOverlay(rgba,[[b.bottom,b.left],[b.top,b.right]],name=name,opacity=.75,show=name=='TWI').add_to(m)
    if buildings is not None and len(buildings):
        folium.GeoJson(buildings.to_json(),name='Building footprints',style_function=lambda _: {'color':'red','weight':1,'fillOpacity':.35}).add_to(m)
    folium.LayerControl().add_to(m); return m
