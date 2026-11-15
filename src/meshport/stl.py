"""Scene -> STL: the triangles of every mesh where the scene places them, as binary STL.

STL has no units and no up direction of its own; 3D printing reads it as millimetres with Z up,
so that is what gets written (the scene's meters and Y up, converted). Triangles keep their
winding: the normal of each is worked out from its corners.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from .scene import MeshportError, Scene

_RECORD = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("extra", "<u2")])
_STEP = 1 << 14  # triangles worked on at once


def read(data: bytes, base_dir: str | os.PathLike | None = None) -> Scene:
    raise MeshportError("meshport writes STL files but can't read them")


def _parts(scene: Scene) -> tuple[list, int]:
    """(each mesh as (its points where the scene places them, in millimetres with Z up; its triangles),
    how many triangles in all)."""
    parts = []
    for node, world in scene.walk():
        mesh = node.mesh
        if mesh is None or not len(mesh.face_sizes):
            continue
        if (mesh.face_sizes == 3).all():
            tri = mesh.corners.reshape(-1, 3)
        else:
            tri = mesh.corners[mesh.triangles()]
        if np.linalg.det(world[:3, :3]) < 0:  # mirrored: keep the outside outside
            tri = tri[:, ::-1]
        points = mesh.positions @ world[:3, :3].T + world[:3, 3]
        points = np.stack([points[:, 0], -points[:, 2], points[:, 1]], axis=-1) * 1000.0  # Y up, meters -> Z up, millimetres
        parts.append((points, tri))
    if not parts:
        raise MeshportError("There is no mesh in this scene to write as STL")
    count = sum(len(tri) for _, tri in parts)
    if count > 0xFFFFFFFF:
        raise MeshportError("Too many triangles for an STL file")
    return parts, count


def _fill(rows: np.ndarray, corners: np.ndarray) -> None:
    rows["corners"] = corners
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    rows["normal"] = np.divide(normal, length, out=np.zeros_like(normal), where=length > 0)


def write(scene: Scene) -> bytes:
    parts, count = _parts(scene)
    data = bytearray(84 + count * _RECORD.itemsize)
    data[:80] = b"meshport".ljust(80, b" ")
    data[80:84] = count.to_bytes(4, "little")
    out = np.frombuffer(data, _RECORD, offset=84)
    at = 0
    for points, tri in parts:
        for lo in range(0, len(tri), _STEP):  # (a part at a time: the file is all the room this needs)
            corners = points[tri[lo:lo + _STEP]]
            _fill(out[at:at + len(corners)], corners)
            at += len(corners)
    return bytes(data)


def write_file(scene: Scene, path: str | os.PathLike) -> list[Path]:
    """Write path (.stl) a part at a time, so the file is never held in memory. Returns [path]."""
    path = Path(path)
    parts, count = _parts(scene)
    with open(path, "wb") as f:
        f.write(b"meshport".ljust(80, b" ") + count.to_bytes(4, "little"))
        for points, tri in parts:
            for lo in range(0, len(tri), _STEP):
                corners = points[tri[lo:lo + _STEP]]
                rows = np.zeros(len(corners), _RECORD)
                _fill(rows, corners)
                f.write(rows.tobytes())
    return [path]
