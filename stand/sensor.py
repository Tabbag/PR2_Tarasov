"""Датчик температуры. Один из трёх в вашем варианте неисправен."""
import os
import time

from httpkit import App, log, reply
from params import stand_params
from variant import Variant

V = Variant(os.environ["SEED"])
P = stand_params(V)
NUMBER = int(os.environ["NUMBER"])
reads = 0
app = App()
app.quiet = {"/read"}


@app.route("GET", "/read")
def read(request):
    global reads
    reads += 1
    noise = ((reads * 7 + NUMBER * 3) % 9 - 4) / 10
    value = round(P["base_temp"] + noise, 1)
    if NUMBER == P["faulty"]:
        if P["fault"] == "out_of_range" and reads % 2:
            value = -999.0
        elif P["fault"] == "offset":
            value = round(value + 24.5, 1)
        elif P["fault"] == "silent":
            time.sleep(3)
    return reply({"sensor": NUMBER, "value": value})


if __name__ == "__main__":
    log("INFO", "sensor_ready", number=NUMBER)
    app.run()
