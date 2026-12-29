"""Capture only newly pressed physical buttons, on demand in a settings dialog."""
import joystick_reader as reader

class Capture:
    def __init__(self, inventory=reader.devices, read=reader.buttons):
        self.read = read
        self.devices = {index: min(32, count) for index, _, count in inventory()}
        self.previous = {i: read(i) for i in self.devices}
    def poll(self):
        edges = []
        for i, count in self.devices.items():
            old, now = self.previous[i], self.read(i)
            self.previous[i] = now
            if old is None or now is None:
                continue
            mask = now & ~old & ((1 << count) - 1)
            edges.extend((i, b + 1) for b in range(count) if mask & (1 << b))
        # Ignore simultaneous inputs; require one deliberate new press.
        return edges[0] if len(edges) == 1 else None
