# 12 Assumptions & Sources

## Assumptions made in this build (confirm if the owner/PS allows)
| ID | Assumption | Where used |
|---|---|---|
| X1 | 8 rotavators (one per tractor) exist; PS lists only 8 tractors + 5 seed drills | seed, allocator |
| X2 | Straw reapers are tractor-mounted implements; rate ₹700/acre placeholder | seed, pricing |
| X3 | Bigha = 0.25 acre for Indore (PS example 12 bigha ≈ 3 acres); real sizes vary | unit_conversions |
| X4 | Tool late fee = ₹300/day (= daily rate) | tools |
| X5 | Workday 06:00–18:30, handling buffer 30 min, min billable 1 h, discrepancy 15% | config |
| X6 | est_acres_per_hour: rotavator 1.0, seed drill 3.0, combine 2.5, reaper 2.0 | slot length |
| X7 | Service interval 250 h; hard stop at +100 h (80 h-overdue demo harvester still runs) | maintenance |
| X8 | 30 sprayers + 10 pumps in store | seed |
| X9 | Operators paid wall-clock hours incl. stuck time | operator pay |
| X10 | Income attributed to primary machine (tractor/combine); implements shown as usage | reporting |

## Claims from research (NotebookLM/Gemini note + 34 papers). Status for the pitch
| Claim | Status |
|---|---|
| Farm machinery hire for cultivation is GST-exempt (CBIC 12/2017-CT(R) entry 54(d)); non-farm haulage taxable; no ITC on tech spend | **PS says no GST (safe).** Entry/ITC details: to confirm |
| SMAM 40% subsidy hard-capped at ~₹7.68 lakh per combine (Oct 2026 guidelines) | **to confirm** before quoting |
| MP stubble burning (from 1 May 2025): loss of state ₹6,000 CM-KKY + MSP sales (not PM-KISAN) | **to confirm**; PS says Kisan Samman Nidhi → UI text kept generic |
| Meta ended free in-window utility WhatsApp templates 1 Oct 2026 (₹0.115 + GST); TRAI DLT ₹5,900 + KYC friction | **to confirm**; only used to justify "outbox + wa.me" |
| 82.1% rural HH smartphone (MoSPI 2025) vs 41.7% individual in a TN study; MP second-lowest rural tele-density (TRAI) | cite as "household vs individual readiness differs" |
| Most CHCs book by phone/in person (~85%); app awareness ~15% (CEEW 2025 Punjab, 65 CHCs) | cite with scope (Punjab sample) |
| GPS area error ~±10% small plots (Sha25c; Sey16 4–7% mean) | peer-reviewed; safe |
| Self-reported area biased; showing GPS didn't fix it (Car13, Dil16, Aba23) | safe |
| Marketplaces underperform human-mediated models (Dau20, Ngi25, Gat26) | safe |
| Fuel ≈46% of annual CHC cost; delayed payment top constraint (Jog26, 20 Chhattisgarh CHCs) | safe with scope |
| Bigha portals disagree 2.27–3× in MP | to confirm; reason for config |
| DPDP Rules 2025 deadline ~13 May 2027 | to confirm; consent log is P2 |
Never state these as legal advice. Never claim GPS is exact, that MP penalties hit PM-KISAN, or that the combine subsidy is a flat 40%.
