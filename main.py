"""Cash-first momentum bot for hourly Solana paper bars.

Protocol: agent-fun/bars-replay/v1. Reads hello, batch and done
lines on stdin, answers every batch with one reply line holding
its orders. Deterministic: no clock, no network, no randomness.
"""
import json
import math
import sys

PROBE_SYMBOLS = ("SOL", "WETH", "JITOSOL", "RAY")
PROBE_FRACTION = 0.015
PROBE_SELL_SEQ = 3
FIRST_SIGNAL_SEQ = 18
REBALANCE_EVERY = 6
LAST_ENTRY_SEQ = 60
LOOKBACK = 18
MAX_HOLDINGS = 4
TARGET_WEIGHT = 0.20
MIN_SCORE = 0.45
STOP_LOSS = -0.07
TRAIL_ARM = 0.08
TRAIL_GAP = 0.10
SLIPPAGE_BPS = 300
MIN_NOTIONAL = 1_000_000


class Bot:
    def __init__(self, hello):
        self.symbols = [row["symbol"] for row in hello["symbols"]]
        self.scales = {row["symbol"]: row for row in hello["symbols"]}
        self.quote_scale = hello["capital"]["quote_scale"]
        self.cash = int(hello["capital"]["quote_units"])
        self.equity = self.cash
        self.positions = {}
        self.closes = {symbol: [] for symbol in self.symbols}
        self.latest_close = {}
        self.peak_gain = {}
        self.counter = 0


    def next_id(self):
        self.counter += 1
        return "o%d" % self.counter

    def buy_order(self, symbol, amount):
        return {
            "side": "buy",
            "client_id": self.next_id(),
            "symbol": symbol,
            "notional_quote_units": str(int(amount)),
            "max_slippage_bps": SLIPPAGE_BPS,
        }

    def sell_order(self, symbol, qty):
        return {
            "side": "sell",
            "client_id": self.next_id(),
            "symbol": symbol,
            "qty": str(int(qty)),
            "max_slippage_bps": SLIPPAGE_BPS,
        }

    def position_value(self, symbol):
        held = self.positions.get(symbol)
        price = self.latest_close.get(symbol)
        if held is None or price is None:
            return 0
        row = self.scales[symbol]
        numerator = held["qty"] * price * 10 ** self.quote_scale
        denominator = 10 ** (row["qty_scale"] + row["price_scale"])
        return numerator // denominator

    def gain(self, symbol):
        held = self.positions.get(symbol)
        if held is None or held["cost"] <= 0:
            return 0.0
        return self.position_value(symbol) / held["cost"] - 1.0


    def apply_batch(self, batch):
        for bar in batch["bars"]:
            symbol = bar["symbol"]
            close = int(bar["c"])
            self.latest_close[symbol] = close
            history = self.closes.setdefault(symbol, [])
            history.append(close)
            if len(history) > 96:
                del history[:-96]
        account = batch["account"]
        self.cash = int(account["cash_quote_units"])
        self.equity = int(account["equity_quote_units"])
        fresh = {}
        for row in account["positions"]:
            fresh[row["symbol"]] = {
                "qty": int(row["qty"]),
                "cost": int(row["cost_quote_units"]),
            }
        self.positions = fresh
        for symbol in list(self.peak_gain):
            if symbol not in self.positions:
                del self.peak_gain[symbol]

    def score(self, symbol):
        history = self.closes.get(symbol, [])
        if len(history) <= LOOKBACK:
            return None
        window = history[-(LOOKBACK + 1):]
        if any(price <= 0 for price in window):
            return None
        drift = math.log(window[-1] / window[0])
        steps = []
        for earlier, later in zip(window, window[1:]):
            steps.append(math.log(later / earlier))
        mean = sum(steps) / len(steps)
        variance = sum((step - mean) ** 2 for step in steps) / len(steps)
        volatility = math.sqrt(variance) + 0.002
        return drift / (volatility * math.sqrt(LOOKBACK))


    def probe_orders(self, seq):
        if seq == 0:
            orders = []
            for symbol in PROBE_SYMBOLS:
                if symbol not in self.latest_close:
                    continue
                amount = int(self.equity * PROBE_FRACTION)
                if amount >= MIN_NOTIONAL:
                    orders.append(self.buy_order(symbol, amount))
            return orders
        if seq == PROBE_SELL_SEQ:
            orders = []
            for symbol in PROBE_SYMBOLS:
                held = self.positions.get(symbol)
                if held is not None and held["qty"] > 0:
                    orders.append(self.sell_order(symbol, held["qty"]))
            return orders
        return []

    def risk_orders(self):
        orders = []
        for symbol in sorted(self.positions):
            gain = self.gain(symbol)
            peak = max(self.peak_gain.get(symbol, gain), gain)
            self.peak_gain[symbol] = peak
            trailing = peak >= TRAIL_ARM and gain <= peak - TRAIL_GAP
            if gain <= STOP_LOSS or trailing:
                held = self.positions[symbol]
                orders.append(self.sell_order(symbol, held["qty"]))
                self.peak_gain.pop(symbol, None)
        return orders


    def ranked(self):
        scored = []
        for symbol in self.symbols:
            value = self.score(symbol)
            if value is not None:
                scored.append((value, symbol))
        scored.sort(reverse=True)
        return [symbol for value, symbol in scored if value > MIN_SCORE]

    def rebalance_orders(self, seq, already_selling):
        if seq < FIRST_SIGNAL_SEQ or seq > LAST_ENTRY_SEQ:
            return []
        if (seq - FIRST_SIGNAL_SEQ) % REBALANCE_EVERY != 0:
            return []
        wanted = self.ranked()[:MAX_HOLDINGS]
        orders = []
        for symbol in sorted(self.positions):
            if symbol not in wanted and symbol not in already_selling:
                held = self.positions[symbol]
                orders.append(self.sell_order(symbol, held["qty"]))
                self.peak_gain.pop(symbol, None)
        budget = self.cash
        for symbol in wanted:
            if symbol in already_selling:
                continue
            target = int(self.equity * TARGET_WEIGHT)
            have = self.position_value(symbol)
            amount = min(target - have, budget)
            if amount >= MIN_NOTIONAL:
                orders.append(self.buy_order(symbol, amount))
                budget -= amount
        return orders

    def decide(self, seq):
        probes = self.probe_orders(seq)
        if probes:
            return probes
        risk = self.risk_orders()
        selling = {order["symbol"] for order in risk}
        return risk + self.rebalance_orders(seq, selling)



def main():
    bot = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        message = json.loads(line)
        kind = message.get("type")
        if kind == "hello":
            bot = Bot(message)
        elif kind == "batch":
            bot.apply_batch(message)
            reply = {
                "type": "reply",
                "seq": message["seq"],
                "orders": bot.decide(message["seq"]),
            }
            sys.stdout.write(json.dumps(reply, separators=(",", ":")) + "\n")
            sys.stdout.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
