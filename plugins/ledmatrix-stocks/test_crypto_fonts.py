#!/usr/bin/env python3
"""Regression test: crypto rows use the customization.crypto fonts.

customization.crypto.{symbol,price,price_delta}.{font,font_size} were declared
and shown in the web UI, but the renderer loaded fonts from
customization.stocks only, so crypto always drew in the stock fonts. Now a
crypto row draws with the crypto fonts (unset crypto keys fall back to the
stock ones), a stock row is unchanged, and the old shared
customization.fonts block still applies to both.
"""

import logging
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
_core = os.environ.get("LEDMATRIX_CORE")
_candidates = [Path(_core)] if _core else []
_candidates.append(HERE.parents[2] / "LEDMatrix")
for candidate in _candidates:
    if (candidate / "src").is_dir():
        sys.path.insert(0, str(candidate))
        os.chdir(str(candidate))  # fonts resolve under assets/fonts
        break

from display_renderer import StockDisplayRenderer  # noqa: E402


def _size(font):
    return getattr(font, "size", None)


def _renderer(customization):
    return StockDisplayRenderer({"customization": customization}, 128, 32,
                                logging.getLogger("test"))


def main():
    failures = []

    def check(label, ok):
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
        if not ok:
            failures.append(label)

    font = "PressStart2P-Regular.ttf"
    r = _renderer({
        "stocks": {e: {"font": font, "font_size": 8} for e in ("symbol", "price", "price_delta")},
        "crypto": {"symbol": {"font": font, "font_size": 12},
                   "price": {"font": font, "font_size": 10},
                   "price_delta": {}},
    })
    sym, price, delta = r._fonts_for(True)
    check("crypto symbol uses its own size (12)", _size(sym) == 12)
    check("crypto price uses its own size (10)", _size(price) == 10)
    check("unset crypto change font falls back to the stock one (8)", _size(delta) == 8)
    check("stock row keeps the stock fonts",
          [_size(f) for f in r._fonts_for(False)] == [8, 8, 8])

    legacy = _renderer({"fonts": {"symbol": {"font": font, "font_size": 9}},
                        "crypto": {"symbol": {"font": font, "font_size": 12}}})
    check("legacy shared customization.fonts still applies to crypto",
          _size(legacy._fonts_for(True)[0]) == 9)

    # A real render with each kind of row, so the wiring is exercised end to end.
    for is_crypto in (False, True):
        data = {"price": 123.45, "change": 1.2, "change_percent": 0.98,
                "is_crypto": is_crypto, "price_history": []}
        try:
            img = r.create_stock_display("BTC-USD" if is_crypto else "AAPL", data)
            ok = img is not None and img.height == 32
        except Exception as exc:  # noqa: BLE001
            ok = False
            print("     ", exc)
        check(f"renders a {'crypto' if is_crypto else 'stock'} row", ok)

    print("All tests passed." if not failures else f"{len(failures)} test(s) failed.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
