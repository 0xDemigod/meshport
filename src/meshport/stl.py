"""Scene -> STL: the triangles of every mesh where the scene places them, as binary STL.

STL has no units and no up direction of its own; 3D printing reads it as millimetres with Z up,
so that is what gets written (the scene's meters and Y up, converted). Triangles keep their
winding: the normal of each is worked out from its corners.
"""

from __future__ import annotations

import os

import numpy as np

from .scene import MeshportError, Scene

_RECORD = np.dtype([("normal", "<f4", 3), ("corners", "<f4", (3, 3)), ("extra", "<u2")])


def read(data: bytes, base_dir: str | os.PathLike | None = None) -> Scene:
    raise MeshportError("meshport writes STL files but can't read them")


def write(scene: Scene) -> bytes:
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
        parts.append(points[tri])
    if not parts:
        raise MeshportError("There is no mesh in this scene to write as STL")
    tri = np.concatenate(parts)
    tri = np.stack([tri[..., 0], -tri[..., 2], tri[..., 1]], axis=-1) * 1000.0  # Y up, meters -> Z up, millimetres
    if len(tri) > 0xFFFFFFFF:
        raise MeshportError("Too many triangles for an STL file")
    out = np.zeros(len(tri), _RECORD)
    out["corners"] = tri
    normal = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    length = np.linalg.norm(normal, axis=1, keepdims=True)
    out["normal"] = np.divide(normal, length, out=np.zeros_like(normal), where=length > 0)
    return b"meshport".ljust(80, b" ") + len(tri).to_bytes(4, "little") + out.tobytes()
