# ruff: noqa: T201
"""MT5 connectivity smoke test (run on Windows with a DEMO terminal).

Verifies that the MetaTrader5 terminal can be initialized and that account,
symbol and rate data are available. Linux cannot run this (MT5 is Windows-only).
"""

import os

from dotenv import load_dotenv


def main() -> None:
    load_dotenv()
    import MetaTrader5 as mt5  # noqa: N813 - conventional MT5 alias

    ok = mt5.initialize(
        path=os.getenv("MT5_PATH"),
        login=int(os.getenv("MT5_LOGIN", "0")),
        password=os.getenv("MT5_PASSWORD"),
        server=os.getenv("MT5_SERVER"),
        timeout=int(os.getenv("MT5_TIMEOUT", "60000")),
    )
    print("initialize:", ok, mt5.last_error())
    print("account:", mt5.account_info())
    symbol = os.getenv("MARKET_SYMBOL", "XAUUSD")
    print("symbol:", mt5.symbol_info(symbol))
    print("rates:", mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_M1, 0, 5))
    mt5.shutdown()


if __name__ == "__main__":
    main()
