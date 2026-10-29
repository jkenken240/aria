# Sample Project: "Greenfield Heights Phase 1" (fictional)

Use this to generate demo data, a sample DXF, and the demo video. Everything here is invented.

- Country: PH (also run the same project as CA and US for the demo)
- Site: 2-lane subdivision road, 100 m long, 6.0 m carriageway
- Pavement: 200 mm concrete on 150 mm aggregate base course
- Curb and gutter: both sides
- Drainage: 50 m of 600 mm diameter pipe, trench 0.9 m wide, 1.5 m deep
- Earthworks: use `cross_sections_sample.csv`
- Guardhouse slab: 6 m x 4 m x 150 mm, 5% waste, with formwork
- Footings: 12 pcs, 1.5 m x 1.5 m x 0.40 m
- Columns: 8 pcs, 0.40 m x 0.40 m x 3.0 m
- Rebar: 50 pcs 12 mm x 6 m, 30 pcs 16 mm x 6 m
- Unit prices: `unit_prices_sample.csv`
- Contingency: 10%

## Sample DXF to generate (with ezdxf)

Create `sample_data/greenfield_sample.dxf` with these layers:
- `CL-ROAD`: road center line, 100 m straight + one 30 m radius curve
- `EDGE-PAVT`: pavement edges, 3.0 m each side of center line
- `CURB`: curb lines, 3.15 m each side
- `DRAIN`: 50 m pipe line
- `LOTS`: 6 closed rectangular lots, 10 m x 15 m each
- `POINTS`: stake-out points every 20 m on the center line

ARIA Stage 1 must read this DXF and report: total length per layer, number of closed lots and their areas (expected 150.000 m2 each, 900.000 m2 total), and the center line points.
