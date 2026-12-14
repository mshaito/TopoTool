"""Optional building footprints from the original notebook's two sources."""
import json, tempfile, shutil
from pathlib import Path
import pandas as pd
import geopandas as gpd
from shapely.geometry import box
from shapely import wkt
import requests
from s2sphere import RegionCoverer, LatLngRect, LatLng
import gdown


def fetch(bounds, source, folder):
    aoi = box(*bounds)
    frames = []
    if source == 'United States':
        # Original county index and SVI county boundaries identify download files.
        archive = Path(folder)/'svi.zip'
        gdown.download(id='1fyp6k1kER9lnPvZuvNNGY-lCPle2noGt',output=str(archive),quiet=True)
        shutil.unpack_archive(archive,folder)
        shp = next(Path(folder).rglob('SVI_2020.shp'))
        counties = gpd.read_file(shp).to_crs(4326)
        counties = counties[counties.intersects(aoi)]
        index = pd.read_csv(Path(__file__).with_name('us_counties.csv'))
        for state, county in counties[['STATE','COUNTY']].drop_duplicates().itertuples(index=False,name=None):
            key = county.replace(' ','').replace('.','')
            rows = index[(index.State==state)&(index.County==key)]
            for url in rows.url.unique():
                with tempfile.TemporaryDirectory(dir=folder) as temp:
                    path=Path(temp)/'build.zip'
                    with requests.get(url,stream=True,timeout=120) as r:
                        r.raise_for_status()
                        with path.open('wb') as f:
                            for chunk in r.iter_content(1024*1024): f.write(chunk)
                    shutil.unpack_archive(path,temp)
                    for p in Path(temp).rglob('*.shp'):
                        g=gpd.read_file(p).to_crs(4326)
                        frames.append(gpd.clip(g,aoi)[['geometry']])
    else:
        cover=RegionCoverer(); cover.min_level=cover.max_level=6; cover.max_cells=1000
        rect=LatLngRect.from_point_pair(LatLng.from_degrees(bounds[1],bounds[0]),LatLng.from_degrees(bounds[3],bounds[2]))
        for cell in cover.get_covering(rect):
            url=f'https://storage.googleapis.com/open-buildings-data/v3/polygons_s2_level_6_gzip_no_header/{cell.to_token()}_buildings.csv.gz'
            with requests.get(url,stream=True,timeout=120) as r:
                if r.status_code==404: continue
                r.raise_for_status()
                with tempfile.TemporaryFile() as f:
                    for chunk in r.iter_content(1024*1024): f.write(chunk)
                    f.seek(0)
                    for df in pd.read_csv(f,compression='gzip',header=None,chunksize=100000):
                        df=df[df[0].between(bounds[1],bounds[3]) & df[1].between(bounds[0],bounds[2])]
                        if len(df): frames.append(gpd.GeoDataFrame(geometry=df[4].map(wkt.loads),crs=4326))
    if not frames: return gpd.GeoDataFrame(geometry=[],crs=4326)
    return gpd.GeoDataFrame(pd.concat(frames,ignore_index=True),geometry='geometry',crs=4326)
