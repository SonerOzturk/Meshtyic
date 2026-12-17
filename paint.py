import numpy as np
from numba import njit
from PIL import Image
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree


RESOLUTION = 256
MARGIN = 8


@njit
def raster_depth(projected, faces, size):
    """Return the closest surface depth in each orthographic image pixel."""
    depth = np.full((size, size), -np.inf, dtype=np.float64)
    for face in faces:
        ax, ay, az = projected[face[0]]
        bx, by, bz = projected[face[1]]
        cx, cy, cz = projected[face[2]]
        denominator = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(denominator) < 1e-10:
            continue
        for y in range(max(0, int(np.ceil(min(ay, by, cy)))), min(size, int(np.floor(max(ay, by, cy))) + 1)):
            for x in range(max(0, int(np.ceil(min(ax, bx, cx)))), min(size, int(np.floor(max(ax, bx, cx))) + 1)):
                a = ((by - cy) * (x - cx) + (cx - bx) * (y - cy)) / denominator
                b = ((cy - ay) * (x - cx) + (ax - cx) * (y - cy)) / denominator
                c = 1.0 - a - b
                if min(a, b, c) >= -1e-8:
                    value = a * az + b * bz + c * cz
                    if value > depth[y, x]:
                        depth[y, x] = value
    return depth


def fit_reference(image, width, height):
    mask = image.getchannel("A").point(lambda value: 255 if value >= 120 else 0)
    bounds = mask.getbbox()
    if bounds is None:
        raise ValueError("Referansın opak bölgesi bulunamadı.")
    fitted = image.crop(bounds).resize((width, height), Image.Resampling.BILINEAR)
    frame = Image.new("RGBA", (RESOLUTION, RESOLUTION))
    frame.paste(fitted, ((RESOLUTION - width) // 2, (RESOLUTION - height) // 2))
    return np.asarray(frame)


def align(positions, faces, references, up, front):
    screen_right = np.cross(up, front)
    cameras = {"front": front, "left": screen_right, "back": -front}
    views = []
    score = 0.0
    max_subject = RESOLUTION - 2 * MARGIN
    for name, image in references.items():
        camera = cameras[name]
        right = np.cross(up, camera)
        xy = np.column_stack((positions @ right, positions @ -up))
        low = xy.min(axis=0)
        spans = np.maximum(xy.max(axis=0) - low, 1e-9)
        scale = (max_subject - 1) / spans.max()
        width, height = np.maximum(2, np.rint(spans * scale).astype(int) + 1)
        origin = np.array(((RESOLUTION - width) // 2, (RESOLUTION - height) // 2))
        xy = (xy - low) / spans * (np.array([width, height]) - 1) + origin
        projected = np.column_stack((xy, positions @ camera))
        depth = raster_depth(projected, faces, RESOLUTION)
        frame = fit_reference(image, width, height)
        subject = frame[:, :, 3] >= 120
        silhouette = np.isfinite(depth)
        intersection = np.count_nonzero(subject & silhouette)
        union = np.count_nonzero(subject | silhouette)
        left, top, right_edge, bottom = image.getchannel("A").getbbox()
        reference_aspect = (right_edge - left) / (bottom - top)
        aspect = spans[0] / spans[1]
        score += intersection / max(union, 1) - 0.24 * min(abs(np.log(aspect / reference_aspect)), 2)
        views.append((frame, subject, projected, depth, camera, name))
    return score, views


def project_colors(mesh, references):
    vertices = np.asarray(mesh.vertices, dtype=np.float64)
    normals = np.asarray(mesh.vertex_normals, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int32)
    if not np.isfinite(vertices).all() or not np.isfinite(normals).all():
        raise ValueError("Modelde geçersiz yüzey koordinatları var.")
    x, y, z = np.eye(3)
    # Front and up conventions can differ between GLB exporters. Match silhouettes.
    best = None
    for up in (y, -y):
        for front in (z, -z, x, -x):
            candidate = align(vertices, faces, references, up, front)
            if best is None or candidate[0] > best[0] + 0.015:
                best = candidate
    colors = np.zeros((len(vertices), 3))
    confidence = np.zeros(len(vertices))
    tolerance = max(np.ptp(vertices, axis=0)) * 0.012
    for frame, mask, projected, depth, camera, name in best[1]:
        px, py = np.rint(projected[:, :2]).astype(int).T
        depths = depth[py, px]
        visible = ~np.isfinite(depths) | (projected[:, 2] >= depths - tolerance)
        distances, closest = distance_transform_edt(~mask, return_indices=True)
        gap = distances[py, px]
        sy, sx = closest[:, py, px]
        facing = np.maximum(0, normals @ camera)
        weight = visible * (facing ** 2) * np.maximum(0, 1 - gap / 15)
        if name == "front":
            weight *= 1.4
        rgb = frame[sy, sx, :3].astype(np.float64) / 255
        linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
        colors += linear * weight[:, None]
        confidence += weight

    known = confidence > 0.002
    if not known.any():
        raise ValueError("Referans renkleri yüzeyle hizalanamadı.")
    colors[known] /= confidence[known, None]
    if not known.all():
        _, nearest = cKDTree(vertices[known]).query(vertices[~known])
        colors[~known] = colors[known][nearest]
    rgb = np.rint(np.clip(colors, 0, 1) * 255).astype(np.uint8)
    return np.column_stack((rgb, np.full(len(rgb), 255, dtype=np.uint8)))
