"""Terrain processing. All distances used in hydrology are in meters."""
import numpy as np
import rasterio as rio
from rasterio.warp import calculate_default_transform, reproject, Resampling
from pathlib import Path
from threading import Lock
import elevation
from pysheds.grid import Grid

DEM_LOCK = Lock()

def analyze(bounds, folder):
    """Download SRTM, project to local UTM, and calculate four terrain layers."""
    folder = Path(folder)
    raw = folder / 'source.tif'
    # elevation uses a shared tile cache; serialize access within this process.
    with DEM_LOCK:
        elevation.clip(bounds=bounds, output=str(raw), product='SRTM1')
    west, south, east, north = bounds
    zone = min(60, int(((west+east)/2+180)//6)+1)
    crs = f'EPSG:{32600+zone if (south+north)/2>=0 else 32700+zone}'
    with rio.open(raw) as src:
        transform, width, height = calculate_default_transform(src.crs, crs, src.width, src.height, *src.bounds, resolution=30)
        if width*height > 1_000_000:
            raise ValueError('Study area is too large; select a smaller rectangle.')
        profile = dict(driver='GTiff', width=width, height=height, count=1, dtype='float32', crs=crs, transform=transform, nodata=-9999., compress='deflate')
        dem = np.full((height,width), -9999., dtype='float32')
        reproject(source=rio.band(src,1), destination=dem, src_transform=src.transform, src_crs=src.crs, src_nodata=src.nodata, dst_transform=transform, dst_crs=crs, dst_nodata=-9999., resampling=Resampling.bilinear)
    def save(name, data):
        path = folder / (name+'.tif')
        with rio.open(path,'w',**profile) as dst:
            dst.write(np.where(np.isfinite(data),data,-9999).astype('float32'),1)
        return path
    valid = dem != -9999
    if not valid.any(): raise ValueError('No valid elevation data returned.')
    dem_path = save('DEM',dem)
    # D8 routes water to one of eight neighboring cells, as in the notebook.
    grid = Grid.from_raster(str(dem_path))
    terrain = grid.read_raster(str(dem_path))
    conditioned = grid.resolve_flats(grid.fill_depressions(grid.fill_pits(terrain)))
    directions = grid.flowdir(conditioned, dirmap=(64,128,1,2,4,8,16,32), nodata_out=0)
    acc = np.asarray(grid.accumulation(directions, dirmap=(64,128,1,2,4,8,16,32)),dtype=float)
    # Slope from metric gradients; missing neighbors remain missing.
    dy, dx = np.gradient(np.where(valid,dem,np.nan),30.,30.)
    slope = np.degrees(np.arctan(np.hypot(dx,dy)))
    # PySheds accumulation includes the current cell. Specific area = cells * 30 m.
    # A 0.1 degree floor prevents division by zero on flat terrain.
    twi = np.log(np.maximum(acc,1)*30 / np.tan(np.radians(np.maximum(slope,0.1))))
    return {'DEM':dem_path,'Slope':save('Slope',np.where(valid,slope,np.nan)), 'Flow accumulation':save('Flow accumulation',np.where(valid,acc,np.nan)), 'TWI':save('TWI',np.where(valid,twi,np.nan))}
