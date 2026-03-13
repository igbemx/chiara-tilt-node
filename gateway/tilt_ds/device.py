import PyTango
import requests
import time

class TiltNodeDS(PyTango.Device_4Impl):
    def init_device(self):
        PyTango.Device_4Impl.init_device(self)
        self.url = "http://tilt-node.local/tilt.json"
        self.cache = None
        self.cache_ttl = 0.1
        self.last_fetch = 0
        self.set_state(PyTango.DevState.ON)

    def _get_data(self):
        now = time.time()
        if not self.cache or (now - self.last_fetch) > self.cache_ttl:
            r = requests.get(self.url, timeout=0.2)
            self.cache = r.json()
            self.last_fetch = now
        return self.cache

    def read_angle_x(self, attr):
        data = self._get_data()
        vals = [s["angle_x_deg"] for s in data["sensors"]]
        attr.set_value(vals, len(vals))
