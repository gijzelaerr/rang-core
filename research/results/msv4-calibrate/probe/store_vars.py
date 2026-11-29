# SPDX-License-Identifier: MIT
import xarray

for arm in ("xradio", "xms-auto"):
    t = xarray.open_datatree(
        f"D:/rang/outputs/msv4-20261116/ps/{arm}/c11.ps.zarr",
        engine="zarr",
        chunks=None,
    )
    for name, node in t.children.items():
        print(
            arm, name, "vars", list(node.ds.data_vars), "coords", list(node.ds.coords)
        )
        print("  attrs keys", list(node.attrs), "groups", node.attrs.get("data_groups"))
        print("  children", list(node.children))
