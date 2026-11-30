"""Synthetic bench store for the reader choice (msv4-image.md section 5):
a copy of a store whose visibility partitions' time-dimensioned arrays are
tiled K times along time (time shifted by whole spans), each array keeping
its codecs; chunk shapes: an array stored as one chunk stays one chunk,
otherwise its chunk shape is kept. Not used by the gate."""
import json, shutil, sys
from pathlib import Path
import numpy as np
import zarr

src, dst, K = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])
if dst.exists():
    shutil.rmtree(dst)
shutil.copytree(src, dst)
root = zarr.open_group(str(dst), mode="r+")
report = {}
for pname, node in root.groups():
    if "data_groups" not in node.attrs:
        continue
    t = np.asarray(node["time"][:], np.float64)
    period = (t[-1] - t[0]) + (t[1] - t[0] if len(t) > 1 else 1.0)
    for name, arr in list(node.arrays()):
        dims = arr.metadata.dimension_names or ()
        if not dims or dims[0] != "time":
            continue
        data = arr[:]
        tiled = np.concatenate([data] * K, axis=0)
        if name == "time":
            tiled = np.concatenate([t + k * period for k in range(K)])
        one_chunk = tuple(arr.chunks) == tuple(arr.shape)
        chunks = tiled.shape if one_chunk else arr.chunks
        attrs = dict(arr.attrs)
        meta = arr.metadata
        new = zarr.create_array(
            node.store, name=f"{pname}/{name}", shape=tiled.shape, chunks=chunks,
            dtype=arr.dtype, serializer=arr.serializer, compressors=arr.compressors,
            filters=arr.filters, fill_value=meta.fill_value, dimension_names=dims,
            attributes=attrs, overwrite=True,
        )
        new[:] = tiled
        report[f"{pname}/{name}"] = {"shape": list(tiled.shape), "chunks": list(chunks)}
zarr.consolidate_metadata(str(dst))
print(json.dumps(report))
