"""Independent experimental FreeTrack 2.0-compatible pose output.

OFF by default. Start explicitly to use the public FT_SharedMem name.
A private mapping name can be used to test this module without affecting games.
No OpenTrack binaries, models, or original configuration are loaded.
"""
import ctypes
import math
import mmap
import os
import struct
import time

FT_SIZE = 108
FT_POSE_BYTES = 92  # Remaining 16 bytes belong to game / NPClient handshake
GAME_ID_OFFSET = 92
TABLE_OFFSET = 96
GAME_ID2_OFFSET = 104
# Independently implemented compatibility table derived from the publicly
# released OpenTrack game support list: "Star Citizen", game ID 3450.
# CSV token 02CDF4CE4E343EC6B4A200 is decoded using published CSV conventions.
GAME_TABLES = {3450: bytes.fromhex("34 4e ce f4 a2 b4 c6 3e")}
FT_NAME = "FT_SharedMem"
FT_MUTEX = "FT_Mutext"
_FMT = "<Iii20fiiii"
assert struct.calcsize(_FMT) == FT_SIZE


def encode_pose(sequence, yaw, pitch, roll, x=0.0, y=0.0, z=0.0,
                cam_width=0, cam_height=0):
    """Encode a six-axis output in FreeTrack's shared memory layout.

    yaw/pitch/roll input in OpenTrack convention degrees;
    x/y/z in centimeters. FreeTrack wire uses radians and millimeters.
    """
    numbers = (yaw, pitch, roll, x, y, z)
    if not all(math.isfinite(float(v)) for v in numbers):
        raise ValueError("Invalid FT pose")
    if not 0 <= int(sequence) <= 0xffffffff:
        raise ValueError("Sequence out of range")
    conv = (-math.radians(yaw), -math.radians(pitch), math.radians(roll),
            x*10, y*10, z*10)
    packed_floats = (*conv, *conv, *([0.0]*8))
    return struct.pack(_FMT, sequence, int(cam_width), int(cam_height),
                       *packed_floats, 0, 0, 0, 0)


def decode_pose(data):
    if len(data) != FT_SIZE:
        raise ValueError("Expected 108-byte FreeTrack heap")
    values = struct.unpack(_FMT, data)
    return {
        "sequence": values[0],
        "yaw_deg": -math.degrees(values[3]),
        "pitch_deg": -math.degrees(values[4]),
        "roll_deg": math.degrees(values[5]),
        "x_cm": values[6] / 10,
        "y_cm": values[7] / 10,
        "z_cm": values[8] / 10,
    }


class FreeTrackWriter:
    def __init__(self, *, mapping_name=FT_NAME, mutex_name=FT_MUTEX):
        self.mapping_name = mapping_name
        self.mutex_name = mutex_name
        self.heap = None
        self.mutex = None
        self.sequence = 0
        self.active = False
        self.last_valid = 0.0
        self.last_game_id = None

    def start(self):
        if self.active:
            return
        if os.name != "nt":
            raise RuntimeError("FreeTrack output requires Windows")
        if self.mapping_name == FT_NAME:
            # Do not fight another producer. This only checks for the common
            # running OpenTrack executable; users must keep other producers off.
            import subprocess
            running = subprocess.check_output(
                ["tasklist", "/fi", "imagename eq opentrack.exe", "/fo", "csv", "/nh"],
                text=True, errors="replace",
                creationflags=0x08000000
            ).lower()
            if "opentrack.exe" in running:
                raise RuntimeError("Stop OpenTrack before enabling independent FreeTrack output")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
        kernel.CreateMutexW.restype = ctypes.c_void_p
        kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        kernel.WaitForSingleObject.restype = ctypes.c_uint32
        kernel.ReleaseMutex.argtypes = [ctypes.c_void_p]
        kernel.ReleaseMutex.restype = ctypes.c_int
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        kernel.CloseHandle.restype = ctypes.c_int
        self.kernel = kernel
        self.mutex = kernel.CreateMutexW(None, False, self.mutex_name)
        if not self.mutex:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.heap = mmap.mmap(-1, FT_SIZE, tagname=self.mapping_name,
                                  access=mmap.ACCESS_WRITE)
            self.active = True
            self.send(yaw=0.0, pitch=0.0, roll=0.0)
        except Exception:
            self.close()
            raise

    def send(self, yaw, pitch, roll, x=0.0, y=0.0, z=0.0):
        if not self.active or self.heap is None:
            raise RuntimeError("FreeTrack output is not started")
        self.sequence = ((self.sequence + 1) & 0xffffffff) or 1
        data = encode_pose(self.sequence, yaw, pitch, roll, x, y, z)
        wait = self.kernel.WaitForSingleObject(self.mutex, 20)
        if wait not in (0, 0x80):  # WAIT_OBJECT_0, WAIT_ABANDONED
            return False
        try:
            self.heap.seek(0)
            # NPClient writes GameID; the producer must respond with the
            # matching table and GameID2, or NPClient never enables the
            # per-game signed/encrypted TrackIR data stream.
            self.heap.seek(GAME_ID_OFFSET)
            game_id = struct.unpack("<i", self.heap.read(4))[0]
            if self.last_game_id != game_id:
                table = GAME_TABLES.get(game_id, bytes(8))
                self.heap.seek(TABLE_OFFSET)
                self.heap.write(table)
                self.heap.seek(GAME_ID2_OFFSET)
                self.heap.write(struct.pack("<i", game_id))
                self.last_game_id = game_id
                print(f"NPCLIENT_GAME_HANDSHAKE game_id={game_id} "
                      f"key_configured={bool(any(table))}", flush=True)
            self.heap.seek(0)
            self.heap.write(data[:FT_POSE_BYTES])
        finally:
            self.kernel.ReleaseMutex(self.mutex)
        self.last_valid = time.monotonic()
        return True

    def close(self):
        if self.heap is not None and self.active:
            try:
                self.send(0,0,0)
            except (OSError, RuntimeError):
                pass
        self.active = False
        if self.heap is not None:
            self.heap.close()
            self.heap = None
        if self.mutex is not None:
            self.kernel.CloseHandle(self.mutex)
            self.mutex = None

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, *_):
        self.close()
