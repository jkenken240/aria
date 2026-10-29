# Decisions

Format: what — why — alternatives.

1. **Brain runs inside the Python engine process** (FastAPI `/chat`), not in Electron. — One sidecar process, one language for tools, easier tests with a mocked LLM. — Alternative: brain in Node.js; rejected (two tool registries).
2. **Dimensions must carry units** (`length_m: 6`, or `length: "6 m"`). A bare number is rejected with "missing unit". — CLAUDE.md: never guess units. — Alternative: assume metres; rejected.
3. **Unit system per calculation**: if `units` is given it wins; otherwise imperial only when every dimension is imperial. Mixed inputs are converted and the conversion is shown. — Ken's answer #3.
4. **Estimate unit mismatch**: when a quantity's unit differs from the price unit (e.g. m³ vs yd³), the quantity is converted, rounded to 3 decimals (so the line can be checked by hand), then multiplied. The conversion is printed on the estimate line. — Ken's answer #3.
5. **Rebar totals** are the sum of unrounded line weights, then rounded (golden test note). Line weights shown rounded may differ from the total by 0.001 in rare cases. — Matches GT-09.
6. **Net earthworks** shown as a positive number plus a type (cut/fill/balanced). — Matches GT-04 (`net_m3: 430`, `net_type: cut`).
7. **Python 3.14** used (installed on the PC); plan says 3.11+. — Already installed; all packages install.
8. **PH PD 957 and BP 220 IRR** downloaded from the Shelter Cluster Philippines copy (official DHSUD site has no direct PDF). Labeled as a copy in sources.json.
