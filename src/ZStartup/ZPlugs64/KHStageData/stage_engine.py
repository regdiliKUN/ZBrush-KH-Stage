"""Independent OBJ stage backend. No ZBrush/Stager/UI calls.

CLI: python stage_engine.py request.json
The request's directory receives response.json and response.bin, unless response_dir
is provided. Binary response is little-endian float32[4]: status (0 success),
command code, maximum fit/verification residual, scale. Detailed errors are JSON.

Common fields: command, state_path; descriptors: {obj, name, id,
optional expected_vertex_count}.
capture_home: source descriptor. capture_target: source descriptor of same identity.
register: objects descriptors, phase=home|target (default home).
apply: objects descriptors with output; direction=home_to_target|target_to_home;
       backup_ztl must identify an existing uniquely named full-tool backup.
verify: transaction_id and objects descriptors from post-import OBJ re-exports.
        action=abort records a failed/rolled-back transaction without claiming a
        rollback was performed. verify success is the only operation that commits
        the registered phase after apply.
status: no additional fields.

Capture rejects reflection, nonuniform scale/shear and excessive sculpt residual.
Only v XYZ fields are changed by apply; every other byte and v tail is preserved.
OBJ normal records are intentionally untouched (ZBrush must recalculate normals).
Snapshots, state, responses and journal replacements are atomic local file writes.
"""
from __future__ import annotations

import contextlib
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys
import tempfile
import uuid

import numpy as np

SCHEMA = 1
CODES = {"capture_home": 1, "capture_target": 2, "register": 3,
         "apply": 4, "status": 5, "verify": 6}
VERTEX = re.compile(rb"^([ \t]*v[ \t]+)(\S+)([ \t]+)(\S+)([ \t]+)(\S+)(.*)$")


class EngineError(Exception):
    def __init__(self, message, code=-1, details=None):
        super().__init__(message)
        self.code, self.details = code, details or {}


def require(condition, message, code=-1, details=None):
    if not condition:
        raise EngineError(message, code, details)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def atomic_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def atomic_json(path, value):
    atomic_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2,
                                   allow_nan=False) + "\n").encode("utf-8"))


def ipc_string(value):
    """One fixed ZScript MemReadString slot; never split a UTF-8 character."""
    data = str(value if value is not None else "").replace("\0", " ").encode("utf-8")
    data = data[:255].decode("utf-8", errors="ignore").encode("utf-8")
    return data + b"\0" * (256 - len(data))


def response_ipc(response):
    """Small companion to the original 16-byte float response, no JSON parser needed."""
    result = response.get("result", {})
    state = result.get("state", {})
    pending = state.get("pending") or {}
    transaction_id = result.get("transaction_id") or pending.get("transaction_id", "")
    source_key = state.get("capture", {}).get("source_key")
    phase = result.get("phase", state.get("objects", {}).get(source_key, {}).get("phase", ""))
    if response.get("command") == "status" and response.get("ok"):
        capture = state.get("capture", {})
        if "home" not in capture:
            phase = "empty"
        elif "transform" not in capture:
            phase = "home_captured"
    if response.get("command") == "capture_home" and response.get("ok"):
        phase = "home_captured"
    elif response.get("command") == "capture_target" and response.get("ok"):
        phase = "target"
    message = "OK" if response.get("ok") else response.get("error", "Unknown error")
    return b"".join(ipc_string(value) for value in (
        response.get("request_id", ""), transaction_id, message, phase))


def resolve_path(value, root):
    require(isinstance(value, str) and bool(value.strip()), "A nonempty file path is required")
    path = Path(value)
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


@contextlib.contextmanager
def state_lock(path):
    lock = path.with_name(path.name + ".lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise EngineError("State is locked by another process; inspect the lock before retrying", -4,
                          {"lock": str(lock)})
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            out.write(json.dumps({"pid": os.getpid(), "time": now()}))
        yield
    finally:
        lock.unlink(missing_ok=True)


class Obj:
    def __init__(self, path):
        self.path = Path(path)
        self.data = self.path.read_bytes()
        self.lines = self.data.splitlines(keepends=True)
        self.vertices, self.vertex_rows, faces = [], [], []
        self.normal_count, self.texcoord_count = 0, 0
        for index, line in enumerate(self.lines):
            body = line.rstrip(b"\r\n")
            fields = body.split()
            if not fields:
                continue
            if fields[0] == b"v":
                match = VERTEX.match(body)
                require(match is not None, f"Malformed OBJ vertex at line {index+1}")
                try:
                    self.vertices.append([float(match.group(i)) for i in (2, 4, 6)])
                except ValueError as exc:
                    raise EngineError(f"Invalid OBJ coordinate at line {index+1}") from exc
                self.vertex_rows.append((index, match, line[len(body):]))
            elif fields[0] == b"vt":
                self.texcoord_count += 1
            elif fields[0] == b"vn":
                self.normal_count += 1
            elif fields[0] == b"f":
                require(len(fields) >= 4, f"OBJ face has fewer than three vertices at {index+1}")
                face = []
                for token in fields[1:]:
                    # Only vertex connectivity determines ZBrush mesh identity.
                    try:
                        item = int(token.split(b"/")[0])
                    except ValueError as exc:
                        raise EngineError(f"Invalid OBJ face index at line {index+1}") from exc
                    require(item != 0, "OBJ vertex indices cannot be zero")
                    if item < 0:
                        item = len(self.vertices) + item + 1
                    face.append(item)
                faces.append(face)
        self.vertices = np.asarray(self.vertices, dtype=np.float64).reshape((-1, 3))
        require(len(self.vertices) >= 4 and bool(faces), "OBJ must contain at least four vertices and faces")
        require(np.isfinite(self.vertices).all(), "OBJ contains nonfinite coordinates")
        require(all(1 <= i <= len(self.vertices) for face in faces for i in face), "OBJ face index out of range")
        self.faces = faces
        self.topology = {"vertex_count": len(self.vertices), "face_count": len(faces),
                         "face_sha256": digest(json.dumps(faces, separators=(",", ":")).encode("ascii"))}
        self.sha256 = digest(self.data)

    def transformed_bytes(self, matrix):
        matrix = np.asarray(matrix, dtype=np.float64)
        require(matrix.shape == (4, 4) and np.isfinite(matrix).all(), "Invalid stage matrix", -4)
        transformed = self.vertices @ matrix[:3, :3] + matrix[3, :3]
        require(np.isfinite(transformed).all(), "Transform produced nonfinite coordinates", -4)
        lines = list(self.lines)
        for coordinates, (index, match, ending) in zip(transformed, self.vertex_rows):
            values = [format(float(v), ".17g").encode("ascii") for v in coordinates]
            lines[index] = (match.group(1) + values[0] + match.group(3) + values[1]
                            + match.group(5) + values[2] + match.group(7) + ending)
        return b"".join(lines)


def identity(desc):
    require(isinstance(desc, dict), "Object descriptor must be an object")
    name, item_id = desc.get("name"), desc.get("id")
    require(isinstance(name, str) and name.strip(), "Object name is required", -2)
    require(isinstance(item_id, (str, int)) and str(item_id).strip(), "Object id is required", -2)
    return {"name": name, "id": str(item_id)}


def key_for(desc):
    ident = identity(desc)
    return digest((ident["name"] + "\0" + ident["id"]).encode("utf-8"))[:24]


def matching_topology(expected, actual):
    require(expected == actual, "Point count, face count or ordered face connectivity changed", -2,
            {"expected": expected, "actual": actual})


def metrics(a, b):
    distance = np.linalg.norm(a - b, axis=1)
    return {"max_vertex_distance": float(distance.max(initial=0)),
            "rms_vertex_distance": float(np.sqrt(np.mean(distance ** 2)))}


def fit_similarity(home, target, tolerance_abs=1e-5, tolerance_relative=1e-5,
                   nonuniform_tolerance=1e-4):
    matching_topology(home.topology, target.topology)
    a, b = home.vertices, target.vertices
    ac, bc = a - a.mean(0), b - b.mean(0)
    require(np.linalg.matrix_rank(ac) == 3, "Capture needs a nonplanar, nondegenerate mesh", -3)
    linear, _, rank, _ = np.linalg.lstsq(np.column_stack([a, np.ones(len(a))]), b, rcond=None)
    require(rank == 4, "Capture does not determine a unique 3D affine transform", -3)
    determinant = float(np.linalg.det(linear[:3]))
    require(determinant > 0, "Reflection or singular capture is not supported", -3,
            {"affine_determinant": determinant})
    stretch = np.linalg.svd(linear[:3], compute_uv=False)
    nonuniform = float(stretch.max() / stretch.min() - 1)
    require(nonuniform <= nonuniform_tolerance, "Nonuniform scale, shear or sculpted capture rejected", -3,
            {"affine_stretches": stretch.tolist(), "nonuniform_ratio_minus_one": nonuniform})
    u, singular, vt = np.linalg.svd(ac.T @ bc)
    proper = np.ones(3)
    proper[-1] = 1 if np.linalg.det(u @ vt) >= 0 else -1
    rotation = u @ np.diag(proper) @ vt
    scale = float(np.sum(singular * proper) / np.sum(ac ** 2))
    require(1e-6 <= scale <= 1e6, "Uniform scale outside supported range", -3)
    translation = b.mean(0) - scale * a.mean(0) @ rotation
    error = metrics(b, scale * a @ rotation + translation)
    diameter = float(np.linalg.norm(np.ptp(b, axis=0)))
    tolerance = max(tolerance_abs, tolerance_relative * diameter)
    require(error["max_vertex_distance"] <= tolerance, "Capture contains excessive nonrigid deformation", -3,
            {**error, "accepted_tolerance": tolerance})
    matrix = np.eye(4)
    matrix[:3, :3], matrix[3, :3] = scale * rotation, translation
    return {"matrix_row_convention": matrix.tolist(),
            "inverse_matrix_row_convention": np.linalg.inv(matrix).tolist(),
            "scale": scale, "rotation_row_convention": rotation.tolist(),
            "translation": translation.tolist(), "rotation_determinant": float(np.linalg.det(rotation)),
            "affine_stretches": stretch.tolist(), "nonuniform_ratio_minus_one": nonuniform,
            "accepted_tolerance": tolerance, **error}


class Engine:
    def __init__(self, request, request_root):
        self.request, self.root = request, request_root
        self.path = resolve_path(request.get("state_path"), request_root)
        self.assets = self.path.parent / (self.path.stem + ".data")
        self.journal = self.path.with_name(self.path.stem + ".journal.jsonl")
        if self.path.exists():
            self.state = json.loads(self.path.read_text(encoding="utf-8-sig"))
            require(self.state.get("schema_version") == SCHEMA, "Unsupported state version", -4)
        else:
            self.state = {"schema_version": SCHEMA, "session_id": str(uuid.uuid4()),
                          "created_at": now(), "objects": {}, "capture": {}, "pending": None,
                          "used_backup_paths": []}

    def read_obj(self, desc):
        require(isinstance(desc, dict), "Object descriptor must be an object")
        expected = desc.get("expected_vertex_count")
        if "expected_vertex_count" in desc:
            # ZScript's simple pair writer may encode numbers as decimal strings.
            # Do not accept bool, fractional values, signs, or arbitrary coercion.
            require((type(expected) is int and expected > 0)
                    or (isinstance(expected, str) and expected.isascii()
                        and expected.isdecimal() and int(expected) > 0),
                    "expected_vertex_count must be a positive integer or decimal integer string")
            expected = int(expected)
        mesh = Obj(resolve_path(desc.get("obj"), self.root))
        if "expected_vertex_count" in desc:
            require(len(mesh.vertices) == expected,
                    "OBJ vertex count differs from expected full-mesh count; show all points before export", -2,
                    {"expected_vertex_count": expected,
                     "actual_vertex_count": len(mesh.vertices), "obj": str(mesh.path)})
        return mesh

    def save(self, event, details):
        self.state["updated_at"] = now()
        record = {"time": now(), "event": event, "request_id": self.request.get("request_id"), **details}
        old = self.journal.read_bytes() if self.journal.exists() else b""
        # Journal is written before state: a crash can leave an uncommitted event,
        # never a state phase silently committed without its audit entry.
        atomic_bytes(self.journal, old + (json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
        atomic_json(self.path, self.state)

    def no_pending(self):
        require(self.state.get("pending") is None, "A generated transform awaits verify or explicit abort", -4,
                {"pending": self.state.get("pending")})

    def snapshot(self, mesh, label):
        path = self.assets / f"{label}-{uuid.uuid4().hex}.obj"
        atomic_bytes(path, mesh.data)
        return {"obj": str(path), "obj_sha256": mesh.sha256, "topology": mesh.topology}

    def registered(self, desc, mesh):
        key = key_for(desc)
        entry = self.state["objects"].get(key)
        require(entry is not None, "Object is not registered with this exact name and id", -2,
                {"identity": identity(desc)})
        require(entry["identity"] == identity(desc), "Object identity mismatch", -2)
        matching_topology(entry["topology"], mesh.topology)
        return key, entry

    def capture_home(self):
        self.no_pending()
        require(not self.state["capture"], "Home is already captured; use a new state file to replace stages", -4)
        desc = self.request["source"]
        mesh = self.read_obj(desc)
        source_key = key_for(desc)
        self.state["capture"] = {"source_key": source_key, "identity": identity(desc),
                                 "home": self.snapshot(mesh, "home")}
        self.state["objects"][source_key] = {"identity": identity(desc), "topology": mesh.topology,
                                             "phase": "home", "last_obj_sha256": mesh.sha256}
        self.save("capture_home", {"source_key": source_key})
        return {"source_key": source_key, "home": self.state["capture"]["home"]}

    def capture_target(self):
        self.no_pending()
        capture = self.state["capture"]
        require("home" in capture and "transform" not in capture, "Capture home first; stages are immutable once frozen", -4)
        desc = self.request["source"]
        require(key_for(desc) == capture["source_key"], "Target identity differs from Home", -2)
        mesh = self.read_obj(desc)
        home = Obj(capture["home"]["obj"])
        require(home.sha256 == capture["home"]["obj_sha256"], "Captured Home reference was modified", -4)
        fit = fit_similarity(home, mesh)
        capture["target"] = self.snapshot(mesh, "target")
        capture["transform"] = fit
        self.state["objects"][capture["source_key"]].update(phase="target", last_obj_sha256=mesh.sha256)
        self.save("capture_target", {"source_key": capture["source_key"], "fit": fit})
        return fit

    def register(self):
        self.no_pending()
        require("transform" in self.state["capture"], "Both stages must be captured before registration", -4)
        descriptors = self.request.get("objects", [])
        require(bool(descriptors), "No objects supplied")
        keys, additions = set(), {}
        for desc in descriptors:
            mesh = self.read_obj(desc)
            key = key_for(desc)
            require(key not in keys and key not in self.state["objects"], "Identity already registered or duplicated", -2)
            # Duplicate native SubTool ids are known to occur; a different name is
            # required to distinguish them. A complete identity is never guessed.
            keys.add(key)
            phase = desc.get("phase", self.request.get("phase", "home"))
            require(phase in ("home", "target"), "Registration phase must be home or target")
            additions[key] = {"identity": identity(desc), "topology": mesh.topology,
                              "phase": phase, "last_obj_sha256": mesh.sha256}
        self.state["objects"].update(additions)
        self.save("register", {"registered_keys": sorted(additions)})
        return {"registered": additions}

    def apply(self):
        self.no_pending()
        capture = self.state["capture"]
        require("transform" in capture, "Both stages must be captured", -4)
        direction = self.request.get("direction")
        require(direction in ("home_to_target", "target_to_home", "align_to_home", "align_to_target"), "Invalid direction")
        align = direction.startswith("align_to_")
        source_phase, destination_phase = direction.split("_to_")
        backup = resolve_path(self.request.get("backup_ztl"), self.root)
        require(backup.is_file() and backup.suffix.lower() == ".ztl" and backup.stat().st_size > 0,
                "apply requires an existing nonempty full-tool .ztl backup", -4)
        backup_data = backup.read_bytes()
        require(backup_data.startswith(b"ZBrush File."), "Backup lacks a ZBrush file header", -4)
        backup_key = os.path.normcase(str(backup))
        require(backup_key not in self.state["used_backup_paths"], "Use a uniquely named ZTL backup for each transaction", -4)
        descriptors = self.request.get("objects", [])
        require(bool(descriptors), "No objects supplied")
        seen, outputs, plans = set(), [], []
        inputs = {str(resolve_path(d.get("obj"), self.root)).casefold() for d in descriptors}
        for desc in descriptors:
            mesh = self.read_obj(desc)
            key, entry = self.registered(desc, mesh)
            require(key not in seen, "Duplicate object identity in transaction", -2)
            seen.add(key)
            require(entry["phase"] in ("home", "target"), "Registered object has invalid stage", -4)
            if not align:
                require(entry["phase"] == source_phase, "Registered object is in the other stage; refusing double transform", -4,
                        {"identity": entry["identity"], "phase": entry["phase"], "expected": source_phase})
            changing_phase = entry["phase"] != destination_phase
            matrix_name = "matrix_row_convention" if entry["phase"] == "home" else "inverse_matrix_row_convention"
            matrix = capture["transform"][matrix_name] if changing_phase else np.eye(4)
            output = resolve_path(desc.get("output"), self.root)
            require(output.suffix.lower() == ".obj", "Output must have .obj extension")
            require(str(output).casefold() not in inputs and str(output).casefold() not in outputs,
                    "Output must not overwrite any input or another output", -4)
            require(not output.exists(), "Output already exists; use a unique output filename", -4)
            outputs.append(str(output).casefold())
            data = mesh.transformed_bytes(matrix)
            plans.append((output, data, {"key": key, "identity": entry["identity"],
                          "topology": mesh.topology, "input": str(mesh.path), "input_sha256": mesh.sha256,
                          "output": str(output), "output_sha256": digest(data),
                          "source_phase": entry["phase"], "transform_applied": changing_phase,
                          "normal_records_unchanged": mesh.normal_count}))
        transaction_id = str(uuid.uuid4())
        pending = {"transaction_id": transaction_id, "created_at": now(), "direction": direction,
                   "destination_phase": destination_phase,
                   "backup_ztl": str(backup), "backup_sha256": digest(backup_data),
                   "objects": [item for _, _, item in plans]}
        # Persist the plan before producing importable output files. A failed write
        # leaves a pending transaction for explicit abort, never a committed phase.
        self.state["pending"] = pending
        self.state["used_backup_paths"].append(backup_key)
        self.save("apply_prepared", {"transaction": pending})
        for output, data, _ in plans:
            atomic_bytes(output, data)
        return {"transaction_id": transaction_id, "pending_import_verification": True,
                "direction": direction, "objects": pending["objects"],
                "scale": capture["transform"]["scale"] if destination_phase == "target" else 1/capture["transform"]["scale"]}

    def verify(self):
        pending = self.state.get("pending")
        require(pending is not None, "No pending transaction", -4)
        require(self.request.get("transaction_id") == pending["transaction_id"], "Transaction id mismatch", -4)
        action = self.request.get("action", "commit")
        require(action in ("commit", "rollback", "abort"), "Invalid verify action", -4)
        if self.request.get("action") == "abort":
            self.state["pending"] = None
            self.save("apply_aborted", {"transaction_id": pending["transaction_id"],
                      "reason": self.request.get("reason", "caller aborted; no rollback claimed")})
            return {"aborted": True, "rollback_performed_by_backend": False}
        backup = Path(pending["backup_ztl"])
        require(backup.is_file() and digest(backup.read_bytes()) == pending["backup_sha256"],
                "Transaction backup was removed or changed; refusing commit", -4)
        descriptors = self.request.get("objects", [])
        by_key = {key_for(desc): desc for desc in descriptors}
        require(len(by_key) == len(descriptors) == len(pending["objects"]), "Verify requires each transaction object exactly once", -2)
        results = []
        for planned in pending["objects"]:
            require(planned["key"] in by_key, "Verify object identity missing", -2)
            actual = self.read_obj(by_key[planned["key"]])
            reference = "input" if action == "rollback" else "output"
            expected = Obj(planned[reference])
            require(expected.sha256 == planned[reference + "_sha256"], "Transaction reference OBJ was modified", -4)
            matching_topology(planned["topology"], actual.topology)
            error = metrics(actual.vertices, expected.vertices)
            tolerance = max(1e-5, 1e-5 * float(np.linalg.norm(np.ptp(expected.vertices, axis=0))))
            require(error["max_vertex_distance"] <= tolerance, "Mesh verification failed; transaction remains pending", -4,
                    {"identity": planned["identity"], **error, "tolerance": tolerance})
            results.append({"key": planned["key"], "actual_obj_sha256": actual.sha256, **error})
        for result in results:
            self.state["objects"][result["key"]].update(last_obj_sha256=result["actual_obj_sha256"])
            if action == "commit":
                self.state["objects"][result["key"]]["phase"] = pending["destination_phase"]
        self.state["pending"] = None
        self.save("apply_rollback_verified" if action == "rollback" else "apply_verified",
                  {"transaction_id": pending["transaction_id"], "results": results})
        source_key = self.state["capture"]["source_key"]
        return {"verified": True, "transaction_id": pending["transaction_id"], "objects": results,
                "rollback_verified": action == "rollback", "rollback_performed_by_backend": False,
                "phase": self.state["objects"][source_key]["phase"],
                "max_vertex_distance": max(r["max_vertex_distance"] for r in results)}

    def status(self):
        return {"state_path": str(self.path), "journal_path": str(self.journal), "state": self.state}

    def run(self):
        command = self.request.get("command")
        require(command in CODES, "Unknown command")
        return getattr(self, command)()


def process_request(path, response_path=None):
    path = Path(path).resolve()
    request = {}
    response_dir = path.parent
    try:
        loaded = json.loads(path.read_text(encoding="utf-8-sig"))
        require(isinstance(loaded, dict), "Request must be a JSON object")
        request = loaded
        if request.get("response_dir"):
            response_dir = resolve_path(request["response_dir"], path.parent)
        state_path = resolve_path(request.get("state_path"), path.parent)
        with state_lock(state_path):
            result = Engine(request, path.parent).run()
        response = {"ok": True, "status": 0, "command": request.get("command"),
                    "request_id": request.get("request_id"), "result": result, "completed_at": now()}
    except Exception as error:
        response = {"ok": False, "status": error.code if isinstance(error, EngineError) else -5,
                    "command": request.get("command"), "request_id": request.get("request_id"),
                    "error": str(error), "error_type": type(error).__name__,
                    "details": error.details if isinstance(error, EngineError) else {}, "completed_at": now()}
    result = response.get("result", {})
    residual = result.get("max_vertex_distance", 0)
    scale = result.get("scale", 1)
    json_path, bin_path = response_dir / "response.json", response_dir / "response.bin"
    if response_path is not None:
        explicit = Path(response_path).resolve()
        if explicit.suffix.lower() == ".bin":
            bin_path, json_path = explicit, explicit.with_suffix(".json")
        else:
            json_path, bin_path = explicit, explicit.with_suffix(".bin")
    atomic_json(json_path, response)
    atomic_bytes(bin_path.with_suffix(".ipc"), response_ipc(response))
    # Binary last is the completion marker. A launcher must use a unique request
    # directory or remove old response files, and check the JSON request_id.
    atomic_bytes(bin_path, struct.pack("<4f", response["status"],
                 CODES.get(request.get("command"), 0), residual, scale))
    return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request_file", nargs="?")
    parser.add_argument("--request", dest="request_option")
    parser.add_argument("--response", help="Explicit JSON or BIN response path; sibling extension gets the other format")
    args = parser.parse_args()
    request_path = args.request_option or args.request_file
    if not request_path:
        parser.error("a request JSON path is required")
    response = process_request(request_path, args.response)
    print(json.dumps(response, ensure_ascii=False, allow_nan=False))
    return 0 if response["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
