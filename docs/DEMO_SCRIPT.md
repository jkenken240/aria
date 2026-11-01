# ARIA — Demo Video Script (about 3 minutes)

Record the screen at 1920×1080. Before you start: open ARIA, make sure the brain badge at the top is green
(Claude or Ollama). Use the sample project "Greenfield Heights Phase 1" (fictional).

---

**0:00 – 0:15 · Start**
- *Show:* ARIA opening, the disclaimer window.
- *Say:* "This is ARIA, a desktop assistant I designed for civil engineering takeoffs and estimates.
  Every result must still be checked by a licensed engineer — ARIA says so on every screen and report."
- *Click:* **I understand**.

**0:15 – 0:50 · Chat calculation**
- *Click:* Country → **PH**.
- *Type:* `Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste.` → Enter.
- *Show:* the result card. Point at the formula, the inputs and **3.780 m³**.
- *Say:* "The AI does not do the math. It picks a tested calculation, and the engine gives the number,
  with the formula, inputs, units and rounding."
- *Type:* `Convert that slab volume to cubic yards.` → *Show:* **4.944 yd³**.

**0:50 – 1:20 · Code question**
- *Type:* `What does the code say about minimum road right-of-way?`
- *Show:* the library card with document, section and page from the Philippine documents.
- *Say:* "Code answers come only from documents in ARIA's library, with the section cited."
- *Click:* Country → **AU**, ask the same question. *Show:* "Not in my library for AU."
- *Say:* "If it is not in the library, ARIA says so. It never invents a clause."

**1:20 – 2:10 · Project and estimate**
- *Click:* **Projects** → name `Greenfield Heights Phase 1`, country PH → **Create**.
- *Click:* **Calculators** → Concrete → **Calculate** → **＋ Add to project**.
  Do the same for **Rebar** and **Formwork**.
- *Click:* **Projects** → Contingency 10, VAT 12 → **Make estimate**.
- *Show:* the estimate lines and the total **PHP 89,372.01**. Point at the "SAMPLE prices" label.
- *Click:* **Export Excel** → **Open in Excel**.
- *Show:* the five sheets; on "Estimate" click a cell in column F to show the live formula.

**2:10 – 2:35 · Imperial and DXF**
- *Click:* Country → **US**, Units → **Imperial**.
- *Type:* `Compute concrete for a 20 x 15 ft slab, 6 in thick, add 10% waste.` *Show:* yd³ results.
- *Click:* **Calculators → DXF drawing → Use sample DXF**. *Show:* 6 lots, 900.000 m² total.

**2:35 – 2:55 · Close**
- *Click:* the ◐ button for dark mode, then **Settings** (show the brain status).
- *Say:* "ARIA runs on Claude, or offline on Ollama. It has 372 automated engine and brain tests and 15 desktop tests.
  Next stages: voice, reminders and PC control."

---
Tips: speak slowly; keep the mouse still while you talk; cut pauses while ARIA is thinking.

---

**Extra scene for version 1.1.0 · Whole-house estimate (about 1 minute)**
- *Type:* `Estimate a 7x7 m bungalow, 3 m height, premium, fully furnished, PH.` → Enter.
- *Show:* the assumptions card (all values marked TYPICAL). *Say:* "ARIA does not ask for what I already gave. She
  fills in what a senior engineer would assume and lets me change it before any price is shown."
- *Type:* `make it 3 bedrooms and set the footing to 1.5 m`, then `use these assumptions`.
- *Show:* the scope from permits to turnover, materials + labor, schedule, fees, benchmark and code checks.
  *Say:* "Code checks come only from the library. If a rule is not there, she says so."
- *Click:* **Export Excel** → open the BOQ and show the Summary and BOQ sheets with live formulas.
- *Show:* the badge "Experience level: 2 of 6".
