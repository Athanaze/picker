"""Estimate import VAT exposure on a Swiss shipment. See switzerland.md."""
import argparse
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

RATE = Decimal("0.081")
TARGET = Decimal("60")
TAX_LIMIT = Decimal("5")


def amount(value):
    try:
        cost = Decimal(value)
    except InvalidOperation as exc:
        raise argparse.ArgumentTypeError("Enter a decimal amount") from exc
    if not cost.is_finite() or cost < 0:
        raise argparse.ArgumentTypeError("Enter a finite nonnegative amount")
    return cost


def screen(goods, freight, fx):
    if fx <= 0:
        raise ValueError("The CHF per USD rate must be positive")
    basis = (goods + freight) * fx
    max_freight = (TARGET / fx - goods).quantize(Decimal(".01"), rounding=ROUND_FLOOR)
    return basis, basis * RATE, max_freight


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("goods", type=amount, help="Net USD on the commercial invoice")
    parser.add_argument("freight", type=amount, help="Freight and all other assessable USD charges")
    parser.add_argument("fx", type=amount, help="Swiss customs selling rate in CHF per USD")
    args = parser.parse_args()
    if not args.fx:
        parser.error("The CHF per USD rate must be positive")
    basis, tax, limit = screen(args.goods, args.freight, args.fx)
    print(f"USD {args.goods + args.freight:.2f} delivered, CHF {basis:.2f} basis, CHF {tax:.4f} calculated VAT.")
    if limit < 0:
        print("Goods alone exceed the CHF 60 planning target.")
    else:
        print(f"Allow USD {limit} for freight and extras at the CHF 60 target.")
    if tax > TAX_LIMIT:
        print("Above CHF 5 calculated VAT. Budget for import VAT and possible clearance fees.")
    elif basis > TARGET:
        print("Above the planning target. Little margin for exchange rate or invoice changes.")
    else:
        print("Within the planning target at the supplied rate. Recheck at import.")
    raise SystemExit(int(basis > TARGET))
