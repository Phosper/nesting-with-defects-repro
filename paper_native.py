"""Native scanline rasterization and single-hide search for the leather tests."""

import ctypes as ct
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import shapely

import leather_test1 as lt

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "paper_search.cpp"
STATS = (
    "climbs",
    "moves",
    "inserted",
    "shortlist_inserted",
    "top_passes",
    "bottom_passes",
    "cycles",
)


def build():
    digest = hashlib.sha256(SOURCE.read_bytes()).hexdigest()[:12]
    ext = ".dll" if os.name == "nt" else ".so"
    target = ROOT / ".cache" / ("paper-" + digest + ext)
    if not target.exists():
        target.parent.mkdir(exist_ok=True)
        if os.getenv("CXX"):
            cc = [os.environ["CXX"]]
        elif os.name != "nt" and shutil.which("c++"):
            cc = ["c++"]
        else:
            cc = [sys.executable, "-m", "ziglang", "c++"]
        args = ["-std=c++17", "-O3", "-shared"]
        if os.name != "nt":
            args.append("-fPIC")
        with tempfile.TemporaryDirectory(dir=target.parent) as temp:
            built = Path(temp) / target.name
            subprocess.run([*cc, *args, str(SOURCE), "-o", str(built)], check=True)
            try:
                built.replace(target)
            except PermissionError:
                if not target.exists():
                    raise
    return target


def bind():
    lib = ct.CDLL(str(build()))
    ptr, i = ct.c_void_p, ct.c_int
    lib.new_catalog.restype = ptr
    lib.new_catalog.argtypes = []
    lib.free_catalog.argtypes = [ptr]
    lib.add_shape.argtypes = [ptr, i, i, ptr]
    lib.raster.argtypes = [i, i, ptr, i, ptr, ct.c_bool]
    for f in [lib.free_catalog, lib.add_shape, lib.raster]:
        f.restype = None
    prefix = [ptr, i, i, i, i, ptr, ptr, ptr]
    lib.search.argtypes = prefix + [i, i, i, i, i, ptr, ptr]
    lib.inspect_pose.argtypes = prefix + [ptr, i, ct.c_bool]
    lib.inspect_pose.restype = ct.c_double
    return lib


lib = None


def native():
    global lib
    if lib is None:
        lib = bind()
    return lib


def raster(geom, origin, step, shape, inner=False):
    out = np.zeros(shape, dtype=np.uint8)
    rings = shapely.get_rings(shapely.get_parts(geom))
    xy, indices = shapely.get_coordinates(rings, return_index=True)
    xy = (xy - origin) / step
    lines = np.column_stack((xy[:-1], xy[1:]))[indices[:-1] == indices[1:]]
    native().raster(
        shape[1], shape[0], out.ctypes.data, len(lines), lines.ctypes.data, inner
    )
    return out


def dimensions(geom, step):
    x, y, u, v = geom.bounds
    return int(np.ceil((v - y) / step)), int(np.ceil((u - x) / step))


def material(b, step, pristine):
    geom = lt.polygon(b["shape"])
    origin = geom.bounds[:2]
    grid = raster(geom, origin, step, dimensions(geom, step), inner=True) * pristine
    for z in b["zones"]:
        zone = lt.polygon(z["shape"])
        lo = np.maximum(
            0, np.floor((np.array(zone.bounds[:2]) - origin) / step).astype(int)
        )
        hi = np.ceil((np.array(zone.bounds[2:]) - origin) / step).astype(int)
        if np.any(hi <= lo):
            continue
        section = grid[lo[1] : hi[1], lo[0] : hi[0]]
        if section.size:
            hit = raster(zone, origin + lo * step, step, section.shape).astype(bool)
            section[hit] = np.minimum(section[hit], z["quality"])
    return grid


def requirement(item, angle, step, pristine):
    geom = lt.oriented(item, angle)
    req = raster(geom, (0, 0), step, dimensions(geom, step))
    if not item["zones"]:
        return req * item.get("min_quality", pristine)
    for q, part in lt.required_regions(item, angle, pristine):
        np.maximum(req, raster(part, (0, 0), step, req.shape) * q, out=req)
    return req


class Catalog:
    def __init__(self, data, step, angles):
        self.pristine = lt.pristine_grade(data)
        self.angles = angles
        self.ids = [i["id"] for i in data["items"]]
        self.masks = []
        self.lib = native()
        self.ptr = self.lib.new_catalog()
        for item in data["items"]:
            for angle in angles:
                req = requirement(item, angle, step, self.pristine)
                if req.max() > self.pristine or req.dtype != np.uint8:
                    raise ValueError("Quality outside the material scale")
                h, w = req.shape
                if not req.any(axis=0).all() or not req.any(axis=1).all():
                    raise ValueError("Empty raster line in piece")
                self.lib.add_shape(self.ptr, w, h, req.ctypes.data)
                self.masks.append(req)

    def __del__(self):
        if getattr(self, "ptr", None):
            self.lib.free_catalog(self.ptr)

    def run(self, grid, weights, demand, initial, method, ph, k, maxit):
        need = np.array([demand[i] for i in self.ids], dtype=np.int32)
        if np.any(need < 0) or ph not in (1, 2, 3) or method not in (1, 2, 3) or k < 1:
            raise ValueError("Invalid inputs for native search")
        poses = np.empty((int(need.sum()), 3), dtype=np.int32)
        if len(initial):
            poses[: len(initial)] = initial
            if np.any(poses[: len(initial)] < 0) or np.any(
                poses[: len(initial), 0] >= len(self.masks)
            ):
                raise ValueError("Invalid initial poses")
        stats = np.zeros(len(STATS), dtype=np.int32)
        if grid.dtype != np.uint8 or not grid.flags.c_contiguous or grid.ndim != 2:
            raise ValueError("Expected a contiguous two-dimensional grade map")
        if weights is not None and not (
            weights.dtype == np.int32
            and weights.flags.c_contiguous
            and weights.shape == grid.shape
        ):
            raise ValueError("Expected an integer weight map matching the grid")
        count = self.lib.search(
            self.ptr,
            grid.shape[1],
            grid.shape[0],
            self.pristine,
            len(self.angles),
            grid.ctypes.data,
            None if weights is None else weights.ctypes.data,
            need.ctypes.data,
            method,
            ph,
            k,
            maxit,
            len(initial),
            poses.ctypes.data,
            stats.ctypes.data,
        )
        if count < 0:
            raise ValueError("Coarse placement did not survive refinement")
        poses = poses[:count]
        mask = np.zeros_like(grid, dtype=bool)
        for t, x, y in poses:
            part = self.masks[t]
            h, w = part.shape
            section = mask[y : y + h, x : x + w]
            if np.any(section & (part > 0)) or np.any(
                grid[y : y + h, x : x + w] < part
            ):
                raise ValueError("Raster verification failed")
            section |= part > 0
        return poses, mask, dict(zip(STATS, stats.tolist()))
