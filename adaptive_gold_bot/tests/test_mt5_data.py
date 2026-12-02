import numpy as np

from data import mt5_data


class FakeMT5:
    TIMEFRAME_H4 = 16388

    def __init__(self, max_ok):
        self.max_ok, self.calls = max_ok, []

    def symbol_select(self, *_):
        return True

    def copy_rates_from_pos(self, symbol, tf, start, n):
        self.calls.append(n)
        if n > self.max_ok:
            return None
        dt = np.dtype([("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"), ("close", "f8"),
                       ("tick_volume", "i8"), ("spread", "i4"), ("real_volume", "i8")])
        a = np.zeros(n, dt)
        a["time"] = 1_700_000_000 + np.arange(n) * 14_400
        a["open"] = a["high"] = a["low"] = a["close"] = 100.0
        return a

    def symbol_info(self, s):
        return type("I", (), {"point": 0.01})()

    def last_error(self):
        return (1, "Success")


def test_small_request_is_actually_sent():
    m = FakeMT5(max_ok=10_000)
    df = mt5_data.fetch_bars(m, "GOLD", "H4", 600)
    assert m.calls == [600] and len(df) == 599           # forming bar dropped


def test_large_request_is_halved_until_accepted():
    m = FakeMT5(max_ok=30_000)
    df = mt5_data.fetch_bars(m, "GOLD", "H4", 99_000)
    assert m.calls == [99_000, 49_500, 24_750] and len(df) == 24_749
