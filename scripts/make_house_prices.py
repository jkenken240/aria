"""Writes the SAMPLE house price lists (sample_data/house_prices_<cc>_sample.csv) for AE, IT, US, CA and AU.

All prices are fictional: SAMPLE — not market rates. Standard prices are set by hand below; economy and premium
use a factor per item group (s = structure, f = finishes, m = services, x = fittings), rounded to a tidy number.
The PH list is separate (its premium prices are the golden-test prices). Run once; the CSV files are the data the
app uses (edit them, not this script, to tune prices).
"""
import csv
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

COUNTRY_F = {"AE": 0.8}  # whole-list factor (AE list was set 20% high, then corrected)
GROUP_F = {"s": (0.92, 1.12), "f": (0.8, 1.6), "m": (0.85, 1.4), "x": (0.6, 1.9)}  # (economy, premium)

STD = {
    "AE": [("site_prep", "lot", 18000, "s"), ("frame_concrete", "m3", 1650, "s"), ("suspended_slab", "m3", 1500, "s"),
           ("stairs", "m3", 2200, "s"), ("slab_on_grade", "m3", 900, "s"), ("roof_slab", "m3", 1500, "s"),
           ("lintels", "m3", 1600, "s"), ("block200", "m2", 95, "s"), ("block100", "m2", 70, "s"),
           ("parapet", "m2", 180, "s"), ("plaster", "m2", 38, "f"), ("waterproofing", "m2", 120, "s"),
           ("roof_insulation", "m2", 55, "s"), ("electrical", "lot", 38000, "m"), ("plumbing", "lot", 42000, "m"),
           ("ac", "lot", 60000, "m"), ("septic_tank", "lot", 22000, "s"), ("sewer_connection", "lot", 9000, "s"),
           ("ceiling", "m2", 85, "f"), ("floor_tile", "m2", 140, "f"), ("wall_tile", "m2", 130, "f"),
           ("paint", "m2", 22, "f"), ("doors", "lot", 28000, "f"), ("windows", "m2", 750, "f"),
           ("lighting", "lot", 12000, "x"), ("kitchen", "lot", 30000, "x"), ("shower_glass", "lot", None, "x", 4500),
           ("stair_finish", "lot", 18000, "f")],
    "IT": [("site_prep", "lot", 9000, "s"), ("frame_concrete", "m3", 1100, "s"), ("floor_beams", "m3", 1050, "s"),
           ("suspended_slab", "m2", 110, "s"), ("stairs", "m3", 1300, "s"), ("ground_floor", "m2", 95, "s"),
           ("lintels", "m3", 1000, "s"), ("block_ext", "m2", 90, "s"), ("block_int", "m2", 45, "s"),
           ("plaster", "m2", 26, "f"), ("etics", "m2", 95, "s"), ("roof_structure", "m2", 160, "s"),
           ("roof_tiles", "m2", 60, "f"), ("electrical", "lot", 9000, "m"), ("plumbing", "lot", 9500, "m"),
           ("heating", "lot", 14000, "m"), ("septic_tank", "lot", 5500, "s"), ("sewer_connection", "lot", 3500, "s"),
           ("ceiling", "m2", 40, "f"), ("floor_tile", "m2", 70, "f"), ("wall_tile", "m2", 60, "f"),
           ("paint", "m2", 10, "f"), ("doors", "lot", 6500, "f"), ("windows", "m2", 520, "f"),
           ("lighting", "lot", 2500, "x"), ("kitchen", "lot", 9000, "x"), ("shower_glass", "lot", None, "x", 900),
           ("stair_finish", "lot", 4500, "f")],
    "US": [("site_prep", "lot", 9000, "s"), ("excavation", "yd3", 30, "s"), ("footings", "yd3", 380, "s"),
           ("foundation_walls", "yd3", 650, "s"), ("dampproofing", "ft2", 2.5, "s"), ("slab_on_grade", "yd3", 450, "s"),
           ("frame_concrete", "yd3", 1400, "s"), ("suspended_slab", "yd3", 1200, "s"), ("rc_stairs", "yd3", 1500, "s"),
           ("lintels", "yd3", 1300, "s"), ("wall_framing_ext", "ft2", 9.5, "s"), ("wall_framing_int", "ft2", 6.5, "s"),
           ("floor_framing", "ft2", 9, "s"), ("stairs", "lot", 6500, "f"), ("cmu_ext", "ft2", 22, "s"),
           ("cmu_int", "ft2", 16, "s"), ("plaster", "ft2", 7, "f"), ("roof_trusses", "ft2", 6.5, "s"),
           ("roofing", "ft2", 5.5, "f"), ("siding", "ft2", 9, "f"), ("electrical", "lot", 16000, "m"),
           ("plumbing", "lot", 18000, "m"), ("hvac", "lot", 15000, "m"), ("septic_tank", "lot", 14000, "s"),
           ("sewer_connection", "lot", 4500, "s"), ("insulation_walls", "ft2", 1.8, "s"),
           ("insulation_ceiling", "ft2", 2.0, "s"), ("drywall", "ft2", 3.2, "f"), ("ceiling", "ft2", 4.5, "f"),
           ("paint", "ft2", 2.2, "f"), ("flooring", "ft2", 7, "f"), ("wall_tile", "ft2", 18, "f"),
           ("soffit", "ft2", 9, "f"), ("doors", "lot", 9000, "f"), ("windows", "ft2", 60, "f"),
           ("lighting", "lot", 3500, "x"), ("kitchen", "lot", 18000, "x"), ("shower_glass", "lot", None, "x", 1800)],
    "CA": [("site_prep", "lot", 14000, "s"), ("excavation", "m3", 38, "s"), ("footings", "m3", 520, "s"),
           ("foundation_walls", "m3", 880, "s"), ("dampproofing", "m2", 32, "s"), ("slab_on_grade", "m3", 600, "s"),
           ("frame_concrete", "m3", 1800, "s"), ("suspended_slab", "m3", 1600, "s"), ("rc_stairs", "m3", 2000, "s"),
           ("lintels", "m3", 1700, "s"), ("floor_framing", "m2", 115, "s"), ("wall_framing_ext", "m2", 135, "s"),
           ("wall_framing_int", "m2", 80, "s"), ("stairs", "lot", 8500, "f"), ("basement_stairs", "lot", 3500, "s"),
           ("block_ext", "m2", 260, "s"), ("block_int", "m2", 190, "s"), ("plaster", "m2", 75, "f"),
           ("roof_trusses", "m2", 80, "s"), ("roofing", "m2", 68, "f"), ("siding", "m2", 115, "f"),
           ("electrical", "lot", 22000, "m"), ("plumbing", "lot", 24000, "m"), ("hvac", "lot", 22000, "m"),
           ("septic_tank", "lot", 28000, "s"), ("sewer_connection", "lot", 7000, "s"),
           ("insulation_walls", "m2", 28, "s"), ("insulation_ceiling", "m2", 30, "s"), ("drywall", "m2", 42, "f"),
           ("ceiling", "m2", 60, "f"), ("paint", "m2", 28, "f"), ("flooring", "m2", 95, "f"),
           ("wall_tile", "m2", 210, "f"), ("soffit", "m2", 115, "f"), ("doors", "lot", 12000, "f"),
           ("windows", "m2", 850, "f"), ("lighting", "lot", 4500, "x"), ("kitchen", "lot", 24000, "x"),
           ("shower_glass", "lot", None, "x", 2400)],
    "AU": [("site_prep", "lot", 16000, "s"), ("raft_slab", "m3", 780, "s"), ("frame_concrete", "m3", 1900, "s"),
           ("slab_on_grade", "m3", 650, "s"), ("suspended_slab", "m3", 1700, "s"), ("rc_stairs", "m3", 2200, "s"),
           ("lintels", "m3", 1700, "s"), ("floor_framing", "m2", 120, "s"), ("stairs", "lot", 9000, "f"),
           ("wall_frames", "m2", 95, "s"), ("brick_veneer", "m2", 180, "s"), ("block_ext", "m2", 210, "s"),
           ("block_int", "m2", 160, "s"), ("plaster", "m2", 70, "f"), ("roof_trusses", "m2", 70, "s"),
           ("roofing", "m2", 75, "f"), ("electrical", "lot", 18000, "m"), ("plumbing", "lot", 24000, "m"),
           ("ac", "lot", 12000, "m"), ("septic_tank", "lot", 22000, "s"), ("sewer_connection", "lot", 9000, "s"),
           ("insulation_walls", "m2", 18, "s"), ("insulation_ceiling", "m2", 20, "s"), ("plasterboard", "m2", 45, "f"),
           ("ceiling", "m2", 55, "f"), ("eaves_lining", "m2", 75, "f"), ("paint", "m2", 24, "f"),
           ("floor_tile", "m2", 95, "f"), ("wall_tile", "m2", 140, "f"), ("doors", "lot", 9000, "f"),
           ("windows", "m2", 600, "f"), ("lighting", "lot", 3500, "x"), ("kitchen", "lot", 22000, "x"),
           ("shower_glass", "lot", None, "x", 1500)],
}


def tidy(x: float) -> str:
    d = Decimal(str(x))
    if d < 10:
        step = Decimal("0.1")
    elif d < 100:
        step = Decimal("1")
    elif d < 1000:
        step = Decimal("5")
    elif d < 20000:
        step = Decimal("50")
    else:
        step = Decimal("500")
    v = (d / step).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * step
    return format(v.normalize(), "f")


def main():
    out = Path(__file__).resolve().parents[1] / "sample_data"
    for cc, rows in STD.items():
        with (out / f"house_prices_{cc.lower()}_sample.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["tier", "item_code", "description", "unit", "unit_price", "note"])
            for tier in ("economy", "standard", "premium"):
                for r in rows:
                    code, unit, std, grp = r[:4]
                    if std is None:  # premium-only item
                        if tier != "premium":
                            continue
                        price = tidy(r[4] * COUNTRY_F.get(cc, 1))
                    else:
                        fe, fp = GROUP_F[grp]
                        price = tidy(std * COUNTRY_F.get(cc, 1) * {"economy": fe, "standard": 1, "premium": fp}[tier])
                    w.writerow([tier, code, code.replace("_", " "), unit, price,
                                "SAMPLE - not market rates (all-in: materials + labor)"])
        print("wrote", cc)


if __name__ == "__main__":
    main()
