"""Check whether Sentinel-1 shows the June 2023 Kakhovka flood over Kherson.

Fetches VV sigma0 (float32) before and after the 6 June 2023 dam breach,
plus the Copernicus DEM, and reports how many pixels look like open water.
Usage (from the project root): uv run python backend/scripts/verify_kherson_flood.py . backend/data/raw/kherson_check
"""
import json, sys, urllib.parse, urllib.request
from pathlib import Path

import numpy as np
import rasterio
from rasterio.io import MemoryFile

project, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)

env = {}
for line in (project / ".env").read_text().splitlines():
    if "=" in line and not line.strip().startswith("#"):
        k, v = line.split("=", 1)
        env[k.strip()] = v.strip().strip('"').strip("'")

tok_req = urllib.request.Request(
    "https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token",
    data=urllib.parse.urlencode({"grant_type": "client_credentials",
                                 "client_id": env["client_id"],
                                 "client_secret": env["client_secret"]}).encode())
token = json.loads(urllib.request.urlopen(tok_req, timeout=30).read())["access_token"]

# Kherson city incl. flooded Korabel / Ostriv districts along the Dnipro
BBOX = [32.55, 46.58, 32.70, 46.68]
W, H = 1150, 1110  # ~10 m pixels

def process(data, evalscript, fmt="image/tiff"):
    payload = {"input": {"bounds": {"bbox": BBOX}, "data": [data]},
               "output": {"width": W, "height": H,
                          "responses": [{"identifier": "default", "format": {"type": fmt}}]},
               "evalscript": evalscript}
    req = urllib.request.Request("https://sh.dataspace.copernicus.eu/api/v1/process",
                                 data=json.dumps(payload).encode(),
                                 headers={"Authorization": f"Bearer {token}",
                                          "Content-Type": "application/json"})
    return urllib.request.urlopen(req, timeout=120).read()

VV = """//VERSION=3
function setup(){return {input:["VV","dataMask"],output:{bands:1,sampleType:"FLOAT32"}};}
function evaluatePixel(s){return [s.dataMask ? 10*Math.log10(Math.max(s.VV,1e-6)) : NaN];}"""
DEM = """//VERSION=3
function setup(){return {input:["DEM"],output:{bands:1,sampleType:"FLOAT32"}};}
function evaluatePixel(s){return [s.DEM];}"""

def s1(frm, to, order):
    return {"type": "sentinel-1-grd",
            "dataFilter": {"timeRange": {"from": frm, "to": to},
                           "acquisitionMode": "IW", "polarization": "DV",
                           "mosaickingOrder": order},
            "processing": {"backCoeff": "SIGMA0_ELLIPSOID", "orthorectify": True}}

def read(b):
    with MemoryFile(b) as m, m.open() as src:
        return src.read(1)

before = read(process(s1("2023-05-20T00:00:00Z", "2023-06-05T23:59:59Z", "mostRecent"), VV))
after = read(process(s1("2023-06-06T06:00:00Z", "2023-06-11T23:59:59Z", "leastRecent"), VV))
dem = read(process({"type": "dem"}, DEM))

np.save(out / "before_vv_db.npy", before); np.save(out / "after_vv_db.npy", after)
np.save(out / "dem.npy", dem)

water_thr = -18.0
valid = np.isfinite(before) & np.isfinite(after)
wb, wa = (before < water_thr) & valid, (after < water_thr) & valid
new = wa & ~wb
px_km2 = (11.5 * 11.1) / (W * H)
print(f"valid fraction: {valid.mean():.2f}")
print(f"water before: {wb.sum()*px_km2:.1f} km2 | after: {wa.sum()*px_km2:.1f} km2 | "
      f"NEW water: {new.sum()*px_km2:.1f} km2")
print(f"VV median before {np.nanmedian(before):.1f} dB, after {np.nanmedian(after):.1f} dB")
print(f"DEM range {np.nanmin(dem):.1f}..{np.nanmax(dem):.1f} m; "
      f"median DEM of new-water pixels {np.nanmedian(dem[new]) if new.any() else float('nan'):.1f} m")

# quick-look PNG: R=before, G=after, B=after  -> new water shows red
def scale(a): return np.clip((np.nan_to_num(a, nan=-25) + 25) / 25 * 255, 0, 255).astype("uint8")
rgb = np.stack([scale(before), scale(after), scale(after)])
with rasterio.open(out / "kherson_s1_change.png", "w", driver="PNG", width=W, height=H,
                   count=3, dtype="uint8") as dst:
    dst.write(rgb)
print("saved", out / "kherson_s1_change.png")
