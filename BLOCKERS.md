# Blockers

Things ARIA could not do alone. Each has a suggested fix.

## B1. Code documents that could not be downloaded automatically

ARIA downloaded 8 free documents (PH 3, CA 1, US 2, IT 2). The ones below failed or have no direct link.
**What to do:** open the link in your browser, download the PDF, then in ARIA go to **Library → Add document**,
pick the country and the file. ARIA indexes it at once.

| Country | Document | Why it failed | Where to get it |
|---|---|---|---|
| AU | NCC 2022 Volume One | Site needs a free ABCB login | https://ncc.abcb.gov.au/editions/ncc-2022 |
| AU | NCC 2022 Volume Two | Site needs a free ABCB login | https://ncc.abcb.gov.au/editions/ncc-2022 |
| AU | Austroads guides | Needs a free Austroads account | https://austroads.gov.au/publications |
| AU | Transport for NSW specifications | Search portal, no direct link | https://standards.transport.nsw.gov.au/ |
| AE | Dubai Building Code 2021 | Site blocks automatic download (returns a web page) | https://www.dm.gov.ae/business/dubai-building-code/ |
| AE | Dubai RTA / Abu Dhabi road manuals | No stable direct link found | https://www.rta.ae/ , https://itc.gov.ae/ |
| PH | PD 1096 basic law (NCC copy) | Website security certificate is wrong; ARIA will not ignore it | https://www.competitive.org.ph/ (or use the DPWH IRR, already downloaded) |
| PH | DPWH Blue Book (Standard Specifications Vol. II) | No direct PDF link | https://dpwh.gov.ph/dpwh/bureaus-and-services/bureau-research-and-standards |
| PH | DPWH Design Guidelines (DGCS) | No direct PDF link | https://www.dpwh.gov.ph/dpwh/references/guidelines_manuals |
| PH | DOLE OSH Standards | No official PDF link found | https://oshc.dole.gov.ph/ |
| CA | Ontario OPSS / OPSD | Search portal, no direct link | https://www.library.mto.gov.on.ca/ |
| US | FHWA publications | Too many; pick the ones you need | https://www.fhwa.dot.gov/resources/ |

Until these are added, ARIA answers "Not in my library for AU" (and for AE), as the rules require.
Paid standards (AS, CSA, ACI, AASHTO, UNI EN Eurocodes) are not included, and ICC codes are read-online only.

## B2. No Claude API key

You chose to add the key later. Chat works with the local Ollama brain (llama3.1). The Claude brain is tested
with a fake (mocked) model only. **What to do:** in ARIA go to **Settings → Claude API key**, paste the key, save.
ARIA uses Claude from the next message.

**After you add the key:** the Claude path has only been checked with a fake AI. Ask Claude Code to run one live
Claude check (one calculation and one code question) and add the result to TEST_REPORT.md.

## B3. The C: drive is almost full (partly fixed)

The tool caches (about 2.2 GB) were moved from C: to `E:\ARIA\.cache`, and builds and tests put their temporary
files on E:. Ollama's models were already on E: and are now in `E:\Ollama\models` (7.7 GB; llama3.1 and
qwen3.5 both listed). Checked 30 Oct 2026: C: went from about 2.4 GB free to 6.4 GB free.
Ollama has also downloaded an update installer (1.6 GB) to `C:\Users\kheng\AppData\Local\Ollama\updates_v2`. It is
not a model and was left alone, because Ollama uses it to update itself. **What to do:** to get that 1.6 GB back,
restart Ollama so it installs the update. Empty the Recycle Bin or run Windows "Disk Clean-up" for more space.

## B4. Install test of ARIA 1.1.0 (solved, with one note)

An older ARIA 1.0.4 is installed for all users in `E:\Apps\ARIA`. The real installer shares its app ID, so a silent
install asks for administrator rights (exit code 1223). That install is yours, so it was not touched.
The installer was tested with a test copy that has a different app ID: 3 of 3 runs passed (see TEST_REPORT.md).
**What to do:** to use 1.1.0, run `ARIA-Setup-1.1.0.exe` and allow the administrator question, or uninstall the old ARIA first.
