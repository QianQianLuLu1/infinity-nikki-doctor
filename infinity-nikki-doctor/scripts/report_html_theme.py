"""Self-contained report styles and interactions. No external resources.

Design patterns only: Grafana's bar gauges and shared filters, Perfetto's time-aligned
tracks and event inspection, Lighthouse's audit rows and Ant Design's descriptions and
disclosures. All rendering and filtering here are local to this document.
"""

from __future__ import annotations

from scripts.html_about import CSS as ABOUT_CSS
from scripts.html_motion import CSS as MOTION_CSS, JS as MOTION_JS
from scripts.retest_ui import CSS as RETEST_CSS, JS as RETEST_JS
from scripts.report_extras import CSS as EXTRA_CSS

CSS = """
:root{--bg:#f1f4f8;--fg:#162d46;--muted:#52687e;--line:#dbe3ec;--card:#fff;--soft:#f3f7fb;
--brand:#135ac1;--hi:#a42d26;--mid:#895300;--low:#156549;--none:#8091a4;--radius:12px;--gap:12px}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{scroll-padding-top:54px}
body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 "Segoe UI","Microsoft YaHei",system-ui,sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.wrap{max-width:1440px;margin:auto;padding:12px 24px 36px}
a{color:var(--brand)}
a:focus-visible,button:focus-visible,summary:focus-visible{outline:3px solid #3186e9;outline-offset:3px}
h1,h2,h3,h4,dl,dd,p{margin:0}
h2{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;font-size:17px;line-height:1.4}
h3{font-size:15px;margin:16px 0 6px}
h4{font-size:14px;margin:10px 0 4px}
p+p{margin-top:6px}
.chips,.tail-meta,.action-head{display:flex;flex-wrap:wrap;align-items:center;gap:5px 7px}
.chip,.badge{display:inline-block;max-width:100%;border-radius:5px;font-size:12px;line-height:1.5;padding:2px 7px;
background:#edf2f8;color:#415975;font-weight:500}
.badge.hi{color:var(--hi);background:#fff0ef}
.badge.mid{color:var(--mid);background:#fff2d5}
.badge.low{color:var(--low);background:#e1f5ee}
.report-head{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:center;gap:0 18px;
border-radius:var(--radius);background:#102c49;color:white;padding:12px 20px 10px}
.mast{display:flex;flex-wrap:wrap;align-items:center;gap:4px 16px}
h1,.audit-title{font-size:21px;font-weight:650;letter-spacing:.015em;line-height:1.45}
.privacy,.stamp,.report-info>summary{font-size:12.5px;color:#d4e3f5}
.privacy{margin-left:auto}
.privacy::before{content:"";display:inline-block;width:6px;height:6px;border-radius:50%;background:#66dacf;margin:0 7px 2px 0}
.report-info{position:relative}
.report-info>summary{color:#fff}
.report-info .body{position:absolute;right:0;top:100%;z-index:8;padding:15px;width:min(460px,80vw);border-radius:9px;
background:white;color:var(--fg);border:1px solid var(--line);box-shadow:0 10px 34px #0c294d24}
.report-info .chips{margin:10px 0}
.metrics{grid-column:1/-1;display:flex;flex-wrap:wrap;align-items:center;gap:6px 0;border-top:1px solid #ffffff2e;margin-top:9px;padding-top:8px}
.metrics>div{display:flex;align-items:baseline;gap:10px;padding:0 24px;border-left:1px solid #ffffff38}
.metrics>div:first-child{padding-left:0;border:0}
.metrics dt{color:#c2d4e8;font-size:13px}
.metrics dd{color:#fff;font-size:15px;font-weight:600}
.metrics>div:first-child dd{color:#84e7d9}
.overview{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--gap);margin-top:12px}
.filters{display:none;flex-wrap:wrap;align-items:center;gap:6px;grid-column:1/-1}
.interactive .filters{display:flex}
.filter-title{font-size:13px;color:var(--muted);margin-right:5px;cursor:help}
.filters button{display:flex;align-items:center;gap:7px;border:1px solid #cfdae6;background:var(--card);border-radius:7px;
padding:5px 11px;font:inherit;font-size:13px;color:var(--fg);cursor:pointer;min-height:32px}
.filters button[aria-pressed="true"]{background:var(--brand);border-color:var(--brand);color:white}
.filters .count{color:var(--muted);font-size:12px}
.filters [aria-pressed="true"] .count{color:#fff}
.block,section.detail,#optional{min-width:0;background:var(--card);border:1px solid var(--line);border-radius:var(--radius)}
.block{padding:11px 18px 10px;display:flex;flex-direction:column}
.block>h2{padding-bottom:8px;border-bottom:1px solid var(--line)}
.block>h2 .badge,.time-title{margin-left:auto}
.time-title{font-size:12px;font-weight:500;color:var(--muted)}
.overview-tail{grid-column:1/-1;display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:var(--gap)}
.overview-tail>.block{grid-column:auto}
.tail-summary{padding:10px 0;flex:1}
.tail-meta{color:var(--muted);font-size:13px}
.tail-meta strong{color:var(--fg);font-size:14px}
.tail-title{margin-top:6px;font-weight:550}
.tail-title .badge{margin-left:8px}
.block-device .tail-title{font-weight:400}
.tail-details,.events-fold,.signals-fold,.more-reasons,.scope-note{border-top:1px solid var(--line);padding-top:8px}
.events-fold,.scope-note{margin-top:auto}
.signals-fold{margin-top:7px}
.more-reasons{margin-bottom:6px}
.card{background:var(--soft);border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:0 0 10px}
.card h3{margin-top:0}
.bar{display:block;height:7px;border-radius:4px;overflow:hidden;background:#e6edf6}
.bar>span{display:block;height:100%;border-radius:4px;background:#246ac7}
.bar.none>span{background:var(--none)}
.score{font-weight:600}
details>summary{display:flex;align-items:center;gap:9px;list-style:none;cursor:pointer;font-weight:550;color:var(--brand);font-size:13px}
details .body{margin-top:9px}
details .body details{margin-top:8px}
.scope-note>summary{font-weight:400;color:var(--muted)}
.rank-row+.rank-row{border-top:1px solid var(--line)}
.rank-row.is-match{background:#edf5ff;box-shadow:inset 3px 0 var(--brand)}
.reason>summary{padding:11px 0;align-items:flex-start;color:var(--fg);gap:12px}
.reason>summary::after{margin-top:6px;color:var(--muted)}
.rank-no{font-size:21px;font-weight:650;line-height:1.1;color:#627c99;min-width:30px;text-align:center}
.rank-row[data-rank="1"] .rank-no,.rank-row.is-match .rank-no{color:var(--brand)}
.rank-main{min-width:0;flex:1}
.rank-title{display:block;font-size:15px;line-height:1.45;font-weight:600}
.rank-metrics{display:flex;align-items:center;gap:5px 10px;flex-wrap:wrap;font-size:12.5px;color:var(--muted);margin-top:6px}
.rank-metrics .bar{flex:0 0 32%;min-width:56px}
html:lang(en) .rank-metrics .bar{flex-basis:26%}
.hyp-row .bar{flex:1}
.rank-score{font-size:13px;color:var(--fg);font-weight:600}
.rank-dim,.rank-count{font-weight:400}
.rank-count{color:var(--brand);margin-left:auto}
.rank-metrics .badge{color:#174c83;background:#e7f1fd}
.rank-metrics .badge.low{background:#edf1f5;color:#435b73}
.rank-metrics .badge.hi{background:#d1e7ff;color:#0a437d}
.reason .body{background:var(--soft);padding:12px;margin:0 0 10px;border-radius:8px}
.reason .chips{margin-bottom:6px}
.excerpt,.excerpt li,.cls-row li{white-space:pre-wrap;font:13px/1.6 ui-monospace,Consolas,monospace}
.timeline{margin-right:10px}
.lane{display:grid;grid-template-columns:var(--lane-label, 182px) minmax(0,1fr);gap:20px;align-items:center;min-height:38px}
.lane-label{font-size:13px;font-weight:600;line-height:1.35;min-width:0;padding:2px 0}
.s-stat{display:block;font-size:12px;font-weight:400;color:var(--muted)}
.lane-track{position:relative;align-self:stretch;background:
linear-gradient(#becddd,#becddd) center/100% 1px no-repeat,
repeating-linear-gradient(90deg,#e7edf5 0 1px,transparent 1px 25%);border-right:1px solid #e7edf5}
.lane.off .lane-label{color:var(--muted)}
.tl-mark{--dot:#1e65c7;position:absolute;top:50%;width:20px;height:20px;margin-left:-10px;margin-top:-10px;
display:grid;place-items:center;border-radius:50%;color:white;text-decoration:none;font-weight:700;font-size:11.5px}
.tl-mark::before{content:"";width:10px;height:10px;background:var(--dot);border:2px solid white;border-radius:50%;box-shadow:0 0 0 1px var(--dot)}
.tl-mark.clustered{background:var(--dot);box-shadow:0 0 0 2px white}
.tl-mark.clustered::before{display:none}
.tl-mark.is-match{outline:3px solid #85bcff;outline-offset:1px;z-index:2}
.tl-mark.is-muted{--dot:#7d899b}
.kind-ue_log{--dot:#0b7d77}
.kind-wer{--dot:#8743a0}
.kind-event_log{--dot:#986000}
.kind-kernel_power_41{--dot:#626e80}
.tl-axis{display:grid;grid-template-columns:var(--lane-label, 182px) minmax(0,1fr);gap:20px;font-size:11.5px;color:var(--muted);margin:4px 10px 8px 0}
.tl-axis>div{display:flex;justify-content:space-between;gap:6px;flex-wrap:wrap}
.tl-axis>div>span:only-child{margin:auto}
.cluster-summary{display:flex;gap:8px 18px;align-items:center;flex-wrap:wrap;background:var(--soft);color:var(--muted);
padding:6px 10px;font-size:13px;border-radius:6px;margin-bottom:10px}
.cluster-summary span:first-child{font-weight:600;color:var(--fg);margin-right:auto}
.filter-feedback{font-size:13px;color:var(--mid)}
.filter-feedback span{display:inline-block;margin:0 10px 8px 0}
.empty{color:var(--muted)}
.tl-list li{margin:5px 0;padding:4px}
.tl-list li:target,.tl-list li:focus{background:#eaf4ff;outline:1px solid #6ca7ed}
.tl-time{font-family:ui-monospace,Consolas,monospace;font-size:12px;color:var(--muted);margin-right:4px}
.cluster-chip{display:inline-flex;flex-wrap:wrap;align-items:center;gap:6px;border:1px solid var(--line);border-radius:8px;padding:3px 10px;font-size:12.5px;background:var(--card)}
.cluster-chip.cross{border-color:#e9b8b4;background:#fdf6f5}
.sig-card{border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:8px 0}
.sig-head{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center}
.sig-title{font-weight:600}
.sig-meta{font-size:12.5px;color:var(--muted)}
.facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 14px;margin:4px 0 6px}
.facts>div{min-width:0}
.facts dt{font-size:12px;color:var(--muted)}
.facts dd{margin:0;overflow-wrap:anywhere}
.spec-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:8px;align-items:start;padding:8px 0;border-top:1px solid var(--line)}
.spec-item{font-weight:600}
.spec-ref{font-size:12.5px;color:var(--muted)}
.cite{font-size:12.5px;color:var(--muted);margin-top:10px;padding-top:8px;border-top:1px dashed var(--line)}
.cite a{color:var(--brand)}
.hyp-row{display:grid;grid-template-columns:26px minmax(0,1fr);gap:8px;padding:8px 0;border-top:1px solid var(--line)}
.hyp-row:first-of-type{border-top:0}
.hyp-no{font-weight:700;color:var(--muted)}
.hyp-label{font-weight:600}
.action-card{border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:8px 0}
.action-title{font-weight:600}
.why{margin:4px 0 0;font-size:13px;color:var(--muted)}
.callout{border-left:4px solid var(--mid);background:#fdf7ec;border-radius:8px;padding:8px 12px;margin:10px 0 0}
.callout p{margin:0}
.cls-row{padding:8px 0;border-top:1px solid var(--line)}
.cls-row:first-of-type{border-top:0}
.cls-head{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;margin-bottom:4px}
.cls-name{font-weight:600}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--line);border-radius:8px;overflow:hidden;font-size:13.5px}
th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{background:var(--soft);font-weight:600;color:#33404f;white-space:nowrap}
tr:last-child td{border-bottom:0}
.table-wrap{max-width:100%;overflow-x:auto}
td code,li code,.facts code{background:var(--soft);border-radius:4px;padding:1px 5px}
code{font-family:ui-monospace,Consolas,monospace;font-size:12.5px;overflow-wrap:anywhere}
pre{white-space:pre-wrap;word-break:break-word;background:var(--soft);border-radius:8px;padding:10px 12px;font:12.5px/1.55 ui-monospace,Consolas,monospace;margin:8px 0}
ul,ol{margin:6px 0 6px 22px;padding:0}
li{margin:3px 0}
li,p{overflow-wrap:anywhere}
.muted{color:var(--muted)}
.small{font-size:12.5px}
.mono{font-family:ui-monospace,Consolas,monospace;font-size:12.5px;word-break:break-all}
.grid-3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--gap)}
footer{margin-top:30px;border-top:1px solid var(--line);padding-top:12px;color:var(--muted);font-size:12.5px}
footer p{margin:2px 0}
.zone{margin-top:18px}
.toc{position:sticky;top:0;z-index:5;display:flex;gap:4px;align-items:center;background:var(--bg);padding:6px 0 9px;
overflow-x:auto;white-space:nowrap;scrollbar-width:thin}
.toc a{padding:6px 10px;text-decoration:none;font-weight:550;font-size:13px;border-radius:6px;color:var(--muted)}
.toc a[aria-current],.toc:not(:has([aria-current])) a:first-child{background:#e0ebfb;color:var(--brand)}
section.detail{margin-bottom:6px;border-radius:8px}
.detail-fold>summary{padding:12px 18px;color:var(--fg)}
.detail-fold h2{font-size:15px}
.detail-fold>div>.body{border-top:1px solid var(--line);padding:14px 18px;margin-top:0}
.detail-fold[open]>summary,section.detail:target summary:first-child{color:var(--brand)}
.detail .callout{margin:0 18px 12px}
#optional{padding:16px}
#optional h2{margin-bottom:10px}
/* Summary and technical view share one offline page. Radios also work without JS. */
body{background:radial-gradient(ellipse at 80% -20%,#fce5eb,transparent 55%),#faf7f5}
.mode-toggle{position:absolute;opacity:0;width:1px;height:1px;margin:0}
.mode-bar,#player,footer,.sample-note{max-width:1160px;margin-inline:auto}
.mode-bar,.switch label,h1,.copy-phrase,.copy-line,.plan-jumps a{display:flex;align-items:center}
.mode-bar{gap:12px;justify-content:space-between;padding:10px 0 18px}
h1{gap:11px;color:#382938}
.glyph{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;
stroke-linejoin:round;flex:none}
h1 .glyph{width:34px;height:34px;padding:5px;color:white;background:#9d4863;border-radius:12px;
box-shadow:0 3px 10px #a64e6524;stroke-width:1.6}
.switch{display:grid;grid-template-columns:1fr 1fr;position:relative;isolation:isolate;
border:1px solid #e5d8dc;background:#ffffffa6;border-radius:12px;padding:3px;gap:4px}
.switch label{justify-content:center;cursor:pointer;border-radius:9px;padding:7px 14px;gap:7px;font-weight:600;color:#645467}
.switch .glyph,.copy-phrase .glyph{width:16px;height:16px}
.switch::before{content:"";position:absolute;inset:3px auto 3px 3px;width:calc(50% - 5px);
border-radius:9px;z-index:-1;background:#f6dde6;box-shadow:inset 0 0 0 1px #73516a1c}
#mode-professional:checked~.mode-bar .switch::before{transform:translateX(calc(100% + 4px));background:#deebfa}
#mode-player:checked~.mode-bar [for=mode-player]{color:#7d2948}
#mode-professional:checked~.mode-bar [for=mode-professional]{color:#183757}
#mode-player:focus-visible~.mode-bar [for=mode-player],#mode-professional:focus-visible~.mode-bar [for=mode-professional]{
outline:3px solid #3186e9;outline-offset:3px}
#mode-player:checked~main #professional,#mode-professional:checked~main #player{display:none}
.sample-note{font-size:13px;margin-bottom:10px;color:#735165}
.audit-note{margin:10px 0 0;background:white;border:1px solid var(--line);border-radius:10px;padding:12px 18px}
.audit-note strong{margin-right:10px}
.audit-note p+p{margin-top:3px}
#player{--ink:#342635;--rose:#8e3d5b;--soft-rose:#fae9ef;--seam:#ebdfe0;
font-size:15px;color:var(--ink);line-height:1.6}
.finding,.plan-group{border-radius:20px;border:1px solid var(--seam);box-shadow:0 4px 18px #70304505}
.finding{padding:22px 188px 20px 28px;position:relative;isolation:isolate;overflow:hidden;
background:linear-gradient(105deg,#fffcfc 10%,#fff5f4 66%,#f9dce5)}
.finding h2{color:var(--rose);font-size:16px;gap:7px 14px}
.finding h2 span{font-size:13px;font-weight:500;color:#795869;border-left:1px solid #ddc5ce;padding-left:14px}
.finding h2 span:empty{display:none}
.cause{margin:10px 0 11px;font-size:clamp(22px,2vw,29px);line-height:1.44;font-weight:700;letter-spacing:.01em;text-wrap:pretty}
#player .field{display:flex;gap:12px;font-size:14px;color:#594f5b;line-height:1.65;margin-top:4px}
#player .finding .field{font-size:15px}
.field strong{flex:none;color:var(--ink);font-weight:600}
.finding .field strong{color:var(--rose)}
.preparation{margin:6px 0;padding:5px 10px;border-inline-start:3px solid var(--tone,var(--rose,var(--brand)));
background:var(--wash,var(--soft-rose,var(--soft)));color:var(--tone,var(--ink,var(--fg)));
font-size:14px;line-height:1.5;break-inside:avoid}
html:lang(zh-CN) .finding .field strong{min-width:4em}
.analysis-details{margin-top:10px;color:#594f5b;font-size:14px}
.analysis-details summary{color:var(--rose);width:fit-content;padding:3px 0}
.analysis-details h3:first-child{margin-top:0}
.orbit{position:absolute;z-index:-1;width:137px;height:137px;right:29px;top:50%;transform:translateY(-50%) rotate(15deg);
border-radius:50%;border:1px solid #cf8d9966;box-shadow:0 0 0 12px #ffffff40,0 0 0 13px #fff6;pointer-events:none}
.orbit:before,.orbit:after,.orbit i,.orbit i:before{content:"";position:absolute}
.orbit:before{inset:12px;border:1px dashed #c2888e77;border-radius:50%}
.orbit:after{width:185px;height:71px;top:30px;left:-27px;transform:rotate(-46deg);border:1px solid #c477805c;border-radius:50%}
.orbit i{inset:0;margin:auto;width:97px;height:97px;z-index:1;background:linear-gradient(47deg,#af586e,#eba89c 62%,#fbe0c7);
clip-path:polygon(50% 0,58% 38%,100% 50%,58% 59%,50% 100%,42% 59%,0 50%,42% 38%)}
.orbit i:before{background:#fff8f3;inset:25%;transform:rotate(45deg);clip-path:inherit}
.orbit i:nth-child(2){inset:0 auto auto 0;width:34px;height:34px;transform:rotate(-24deg)}
.orbit i:nth-child(3){inset:auto 4px 7px auto;width:25px;height:25px;transform:rotate(29deg)}
.plans{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px;margin-top:18px;align-items:start}
.plan-jumps{display:none}
.plan-group{min-width:0;background:#fff;padding:20px 23px 4px;--tone:#155e58;--wash:#ecf7f4;--stroke:#c9e5dd}
.plan-group.manual{--tone:#844456;--wash:#fff2f2;--stroke:#f3d9dc}
.plan-group h2{font-size:19px;margin-bottom:12px;gap:10px;color:var(--tone)}
.plan-group h2 .glyph{width:29px;height:29px;background:var(--wash);padding:4px;border-radius:9px}
.plan-group h2 span{margin-left:auto;font-size:14px;font-weight:600;line-height:1.7;min-width:26px;text-align:center;
background:var(--wash);border:1px solid var(--stroke);border-radius:8px;padding:0 5px}
.approval,.result-note,.manual-note,.empty-plan{padding:13px 15px 14px;background:var(--wash);color:var(--tone);
font-size:14px;line-height:1.6;border-radius:12px}
.empty-plan{margin-bottom:16px}
.approval p+p{margin-top:3px}
.approval .copy-line+p strong{display:inline-block;user-select:all}
.copy-line{justify-content:space-between;gap:6px 14px;flex-wrap:wrap;padding:6px 7px 6px 11px;border:1px solid var(--stroke);
border-radius:9px;background:#fff;margin:8px 0}
.phrase{font-size:16px;user-select:all;cursor:text;color:#114e48}
.copy-phrase{font:inherit;font-size:13px;font-weight:600;gap:5px;padding:6px 10px;color:#fff;background:#17665b;
border:0;border-radius:6px;cursor:pointer}
.consent-note{font-size:13px;color:#48645f}
.plan-item{padding:18px 0}
.plan-item+.plan-item,.support-draft{border-top:1px solid var(--seam)}
.plan-item h3{display:flex;align-items:baseline;gap:9px;font-size:17px;margin:0 0 5px;font-weight:650;text-wrap:pretty}
.item-code{background:var(--wash);color:var(--tone);font-size:14px;font-weight:700;min-width:33px;
border-radius:6px;text-align:center;flex:none;padding:1px 5px}
.item-meta{display:flex;flex-wrap:wrap;align-items:center;font-size:13px;gap:6px 10px;color:#65586a;margin:5px 0 10px}
.item-meta>*+*{border-left:1px solid #e2dcdf;padding-left:10px;line-height:1.25}
.item-meta strong{color:var(--tone)}
.item-meta .single-copy{margin-left:auto;padding:0;border:0}
.single-copy .copy-phrase{color:var(--tone);background:var(--wash);font-size:12px;padding:5px 8px}
.item-meta .risk-medium{color:#865312}
.item-meta .risk-high,.item-meta .state-failed,.item-meta .state-blocked{color:#9f362f}
#player .result{color:var(--tone);background:var(--wash);border-radius:8px;padding:8px 10px;margin-bottom:8px}
.step-map{margin:12px 0 6px;padding:12px 3px 10px;border-radius:12px;
background:var(--wash);color:var(--tone);break-inside:avoid}
.step-map ol{margin:0;padding:0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));list-style:none}
.step-map li{position:relative;text-align:center;margin:0;padding:0 3px;min-width:0;line-height:1.35;
font-weight:600;font-size:13px;overflow-wrap:anywhere;text-wrap:balance}
.step-map svg{display:block;width:32px;height:32px;margin:0 auto 6px;padding:5px;fill:none;stroke:currentColor;
stroke-linecap:round;stroke-linejoin:round;stroke-width:1.6;background:white;border:1px solid var(--stroke);border-radius:10px}
.step-map li+li:before,.step-map li+li:after{content:"";position:absolute;top:16px;opacity:.65}
.step-map li+li:before{width:38%;left:-19%;border-top:1px solid}
.step-map li+li:after{height:6px;width:6px;left:calc(19% - 6px);transform:translateY(-2.5px) rotate(45deg);
border-top:1px solid;border-right:1px solid}
.step-map b{font-size:11px;font-variant-numeric:tabular-nums;margin-right:4px}
@media(max-width:420px){.step-map li{font-size:12px}.step-map b{display:none}}
.step-details,.support-draft details{font-size:14px;margin-top:9px}
.step-details summary,.support-draft summary{font-size:14px;color:var(--tone);width:fit-content}
.step-details .body{background:#faf9f8;padding:8px 14px 10px;border-radius:10px}
.step-details li::marker{color:var(--tone);font-weight:600}
.support-draft{padding-bottom:16px}
.support-draft pre{background:#fcf6f6;font:inherit;user-select:all}
#player h2,#player h3,.cause{text-wrap:balance}
@media (max-width:950px){
.finding{padding-right:140px}
.orbit{right:3px;transform:translateY(-50%) rotate(15deg) scale(.65)}
.plan-group{padding:16px 16px 2px}
.plan-group h2{font-size:17px;gap:7px}
.plans{gap:12px}
.plan-group h2 span{min-width:23px}
}
@media (max-width:1100px){
.overview{grid-template-columns:minmax(0,1fr)}
.metrics>div{padding:0 14px}
}
@media (max-width:760px){.overview-tail{grid-template-columns:minmax(0,1fr)}
.wrap{padding:10px}
.block{padding:13px}
.report-head{padding:12px;display:block}
.mast{display:block}
h1{font-size:18px;margin-bottom:6px}
.privacy,.stamp{font-size:12px}
.stamp{display:block;margin:3px 0}
.report-info .body{position:static;width:100%;box-shadow:none}
.metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px}
.metrics>div{padding:0;border:0;flex-wrap:wrap;gap:2px 6px}
.metrics dt{font-size:12px}
.filter-title{display:none}
.filters{gap:5px;flex-wrap:nowrap;overflow-x:auto;scrollbar-width:thin;padding-bottom:3px}
.filters button{font-size:12.5px;min-height:36px;padding:5px 8px;flex:none;white-space:nowrap}
.block>h2 .badge,.time-title{margin-left:0}
.rank-dim,.rank-count{font-size:12px}
.rank-no{min-width:22px;font-size:17px}
.reason>summary{gap:8px}
.rank-metrics{gap:5px 7px}
.rank-dim{flex-basis:50%}
.timeline,.tl-axis{--lane-label:36%}
.lane{min-height:54px}
.tl-axis>div{justify-content:flex-end}
.tl-axis>div span{flex:1 1 100%;text-align:right}
.s-stat{font-size:11.5px}
.grid-3,.facts{grid-template-columns:minmax(0,1fr)}
.detail-fold>summary,.detail-fold>div>.body{padding:12px}
.mode-bar{padding:3px 0 10px;flex-wrap:wrap;gap:8px}
h1{font-size:17px;margin:0;gap:8px}
h1 .glyph{width:28px;height:28px;padding:4px;border-radius:10px}
.switch{font-size:13px}
.switch label{padding:6px 10px;gap:6px}
.finding{padding:15px 16px;border-radius:16px}
.orbit{display:none}
.finding h2{gap:5px 9px;font-size:15px}
.finding h2 span{padding-left:9px;font-size:12px}
.cause{font-size:20px;margin:7px 0 9px;line-height:1.4}
#player .field,#player .finding .field{font-size:14px;gap:8px;line-height:1.55}
.analysis-details{margin-top:6px}
.plan-jumps{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin-top:10px}
.plan-jumps a{background:white;border:1px solid var(--seam);border-radius:12px;display:block;padding:8px 10px;
font-size:13px;color:var(--ink);text-decoration:none}
.plan-jumps strong{display:block;color:#155e58;margin-bottom:2px}
.plan-jumps a+a strong{color:var(--rose)}
.plans{grid-template-columns:minmax(0,1fr);margin-top:10px}
.plan-group{border-radius:16px;padding:14px 14px 0}
.plan-group h2{margin-bottom:10px}
.approval,.result-note,.manual-note,.empty-plan{padding:10px 12px;font-size:13px}
.copy-line{gap:6px;margin:6px 0;padding:5px 6px}
.phrase{font-size:14px}
.copy-phrase{font-size:12px;padding:6px 8px;min-height:32px}
.consent-note{font-size:12px}
.plan-item h3{font-size:16px}
.plan-item{padding:14px 0}
}
@media (max-width:540px){
.switch{width:100%}
html:lang(en) #player .field{display:block}
html:lang(en) .field strong{margin-right:6px}
html:lang(en) .finding{line-height:1.45}
html:lang(en) .finding .cause{font-size:19px;text-wrap:pretty}
html:lang(en) #player .finding .field{line-height:1.45}
}
@media (max-width:360px){
.plan-group h2{font-size:16px;gap:6px}
.plan-group h2 .glyph{display:none}
}
.traces,.rounds,.source-review{margin:16px 0;background:white;border:1px solid var(--seam,var(--line));
border-radius:16px;padding:18px 22px;color:var(--ink,var(--fg));text-align:left;min-width:0}
.traces h2,.rounds h2,.source-review summary{color:var(--rose,var(--brand))}
.source-review{padding-block:12px;font-size:14px}
.source-review p{border-top:1px solid var(--seam,var(--line));padding:9px 0;overflow-wrap:anywhere}
.rounds ol{list-style:none;margin:10px 0 0;padding:0}
.rounds li{display:grid;grid-template-columns:52px minmax(0,1fr) auto;align-items:center;gap:10px;
border-top:1px solid var(--seam,var(--line));padding:10px 0;break-inside:avoid}
.rounds small{display:block;font-weight:400;color:#645c6a;font-size:13px}
.rounds li span,.rounds b{font-size:14px;color:var(--rose,var(--brand))}
.rounds li:last-child{background:var(--soft-rose,var(--soft));border-radius:8px;border-color:transparent;padding:10px}
.trace-legend{color:#8d4423;font-size:13px;font-weight:500}
.trace-legend:before{content:"";display:inline-block;border-left:2px dashed #ba511a;height:13px;margin-right:6px;vertical-align:middle}
.traces article>p{font-size:13px;color:#60586a}
.traces article+article{border-top:1px solid var(--seam,var(--line));margin-top:16px}
.traces article h3{margin-top:12px}
.trace-grid-box{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:14px 0}
.traces figure{border:1px solid var(--seam,var(--line));border-radius:12px;margin:0;padding:12px 16px;
display:flex;flex-direction:column;justify-content:flex-end;min-width:0;break-inside:avoid;background:#fcfdff}
#player .traces figure{background:#fffcfc}
.traces figcaption{margin-bottom:auto;line-height:1.5}
.traces figcaption strong{display:block;font-size:15px}
.traces figcaption span{font-size:13px;color:#565066}
.traces svg{display:block;width:100%;height:86px;margin:8px 0 4px;overflow:visible}
.trace-grid,.trace-line,.trace-event{fill:none;vector-effect:non-scaling-stroke}
.trace-grid{stroke:var(--seam,var(--line));stroke-width:1}
.trace-line{stroke:var(--rose,var(--brand));stroke-width:2;stroke-linejoin:round}
.traces circle{fill:var(--rose,var(--brand))}
.trace-event{stroke:#ba511a;stroke-width:2;stroke-dasharray:4 3}
.trace-axis{display:flex;justify-content:space-between;color:#655d6d;font-size:12px}
.trace-note{margin-top:6px;line-height:1.6}
.traces .paired-chart svg{height:164px}
.versions p{margin:10px 0}
.versions ul{padding-left:20px}
.versions ul li{display:list-item;border:0;padding:2px 0;background:none}
.versions .version-table{width:100%;table-layout:fixed;margin-top:16px}
.version-table th,.version-table td{padding:10px 8px;text-align:left;overflow-wrap:anywhere;white-space:normal}
.version-table th{width:32%;font-weight:600}
.version-table thead th{background:#f8eced;color:#724052}
.version-table tbody tr:nth-child(even){background:#fcf9f8}
.version-table .profile-diff th{border-left:3px solid #a33f62;padding-left:9px}
.version-table .profile-diff td{font-weight:600;color:#83344e}
.paired-chart .trace-note{font-size:12px;text-align:center;color:#655d6d}
.paired-chart figcaption{display:flex;gap:8px 24px;flex-wrap:wrap}
.paired-chart figcaption strong{display:inline;color:#984457}
.paired-chart figcaption span+span strong{color:#09675e}
.paired-chart .series-1 .trace-line{stroke:#984457}
.paired-chart .series-1 circle{fill:#984457}
.paired-chart .series-2 .trace-line{stroke:#09675e}
.paired-chart .series-2 circle{fill:#09675e}
.share{border:1px solid var(--seam);background:white;border-radius:16px;padding:18px;margin:16px 0}
.share h2{color:var(--rose)}
.share p{margin:6px 0 14px}
.share summary{min-height:44px;padding:10px 0;font-weight:600}
.share pre{margin:0 0 12px;background:#f8f6f5;color:#342635;font:inherit;line-height:1.7;
white-space:pre-wrap;overflow-wrap:anywhere;user-select:all;padding:12px;border-radius:8px}
.copy-summary{font:inherit;min-height:44px;padding:8px 14px;border:0;border-radius:8px;
color:white;background:#17665b;font-weight:600;cursor:pointer;margin-bottom:10px}
.copy-status{position:fixed;z-index:9;bottom:max(18px,env(safe-area-inset-bottom));left:50%;transform:translateX(-50%);
width:max-content;max-width:90%;padding:10px 18px;border-radius:12px;background:#104f48;color:white;pointer-events:none;
box-shadow:0 4px 18px #1935461f}
.copy-status.above{bottom:auto;top:max(18px,env(safe-area-inset-top))}
.copy-status:not(.visible){opacity:0;visibility:hidden}
@media (hover:hover) and (pointer:fine){
.filters button:not([aria-pressed=true]):hover,.toc a:hover{border-color:var(--brand);color:var(--brand);background:#eaf4ff}
.reason>summary:hover .rank-title,.detail-fold>summary:hover{color:var(--brand)}
.switch label:hover,details>summary:hover{background-color:#b6899910}
.tl-mark:hover{outline:3px solid #85bcff;outline-offset:1px;z-index:2}
.copy-phrase:hover,.copy-summary:hover,.copy-recovery:hover{background:#0d554b}
.single-copy .copy-phrase:hover{background:#d0eee8}
.plan-jumps a:hover,.review-links a:hover{border-color:var(--rose)}
}
@media screen and (prefers-reduced-motion:no-preference){
.copy-status:not(.visible){transition:opacity var(--touch),visibility 150ms}
.switch::before{transition:transform var(--move),background-color var(--move)}
#player,#professional{animation:settle var(--move)}
h1 .glyph,.orbit i{animation:bloom 420ms var(--ease-out-3)}
.orbit i+i{animation-delay:45ms;animation-fill-mode:backwards}
.rank-row,.tl-mark::before{transition:background-color var(--touch),box-shadow var(--touch)}
.rank-title,.filters .count{transition:color var(--touch)}
.bar span{animation:grow 320ms var(--ease-out-3);transform-origin:left}
@keyframes grow{from{scale:.65 1}}
.traces svg,[data-empty]:not([hidden]){animation:settle 180ms var(--ease-out-3)}
html.follow{scroll-behavior:smooth}
.follow details::details-content{transition:none!important}
@media (hover:hover) and (pointer:fine){.tl-mark:hover{scale:1.1}}
}
.incidents li{padding:10px 0;border-bottom:1px solid var(--line);font-variant-numeric:tabular-nums}
@media(max-width:700px){
.traces,.rounds,.source-review{padding:12px 14px}
.trace-grid-box{grid-template-columns:minmax(0,1fr)}
.traces figure{padding:10px}
.rounds li{grid-template-columns:auto minmax(0,1fr);gap:4px 10px}
.rounds li b{grid-column:2}
}
@media print{
.interactive .filters,.toc,.switch,.copy-phrase,.plan-jumps,.orbit,.share,.copy-status{display:none}
body{background:white}
.wrap{padding:0}
.finding,.plan-group{padding:8px;border:0;box-shadow:none;background:white}
.plans{display:block}
.plan-item,.finding,.plan-group h2,.approval{break-inside:avoid}
.plan-group h2{break-after:avoid}
.mode-bar{margin:0;padding:4px}
.overview,.overview-tail{display:block}
.block,.report-head{display:block;margin-bottom:10px}
.report-head,.report-head *{background:white!important;color:var(--fg)!important}
.report-info .body{position:static;width:100%;box-shadow:none}
.sig-card,.action-card,.rank-row,.lane,tr{break-inside:avoid}
.table-wrap{overflow:visible}
table{table-layout:fixed}
th{white-space:normal}
}
"""

CSS += RETEST_CSS + EXTRA_CSS + MOTION_CSS + ABOUT_CSS
JS = MOTION_JS + RETEST_JS + r"""
(function(){
  "use strict";
  const scope = document.querySelector('[data-dim-scope]');
  const editor = document.getElementById("retest-editor");
  if (editor) NikkiRetest.report(editor, Number(document.documentElement.lang === "en"));
  if (!scope) return;
  const buttons = Array.from(scope.querySelectorAll('.filters button'));
  const items = scope.querySelectorAll('[data-dim-mode="highlight"]');
  const lists = scope.querySelectorAll('[data-filter-list]');
  const tracks = Array.from(scope.querySelectorAll('.lane-track'), track => {
    const points = Array.from(track.querySelectorAll('.tl-mark'), mark => ({
      mark, position: parseFloat(mark.style.left), title: mark.title, href: mark.getAttribute('href')
    })).sort((a, b) => a.position - b.position);
    return {track, points};
  });
  let selected = 'all';

  // Group only dots which collide on this track at the current width. Original event rows
  // and timestamps remain intact. A mixed group opens the first matching event.
  function placeMarkers() {
    const widths = tracks.map(({track}) => track.clientWidth);
    for (const [i, {points}] of tracks.entries()) {
      const width = widths[i];
      if (!width) continue;
      const groups = [];
      for (const point of points) {
        const last = groups[groups.length - 1];
        if (last && (point.position - last[0].position) * width / 100 < 26) last.push(point);
        else groups.push([point]);
      }
      for (const group of groups) {
        const leader = group[0].mark;
        const target = group.find(p => p.mark.dataset.dim === selected) || group[0];
        const label = group.map(p => p.title).join('\n');
        group.forEach(p => { p.mark.hidden = p.mark !== leader; });
        leader.textContent = group.length > 1 ? String(group.length) : '';
        leader.classList.toggle('clustered', group.length > 1);
        leader.classList.toggle('is-match', selected !== 'all' && target.mark.dataset.dim === selected);
        leader.classList.toggle('is-muted', selected !== 'all' && target.mark.dataset.dim !== selected);
        leader.setAttribute('href', target.href);
        leader.setAttribute('aria-label', label);
        leader.title = label;
      }
    }
  }

  function apply(dim, animate = false) {
    const filter = dim !== 'all';
    selected = dim;
    buttons.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.dim === dim)));
    items.forEach(item => {
      const matches = dim === item.dataset.dim;
      item.classList.toggle('is-match', filter && matches);
      if (filter && !matches && item.classList.contains('rank-row')) {
        item.querySelector('details').open = false;
      }
    });
    for (const list of lists) {
      const live = animate && !list.closest('details:not([open])');
      const update = () => {
        for (const row of list.children) {
          if (!row.dataset.dim) continue;
          const hide = filter && row.dataset.dim !== dim;
          if (row.hidden === hide) continue;
          row.hidden = hide;
          if (live && !hide) NikkiMotion.enter(row, 0, 3, 160);
        }
      };
      if (live) NikkiMotion.resize(list, update);
      else update();
    }
    scope.querySelectorAll('[data-empty]').forEach(message => {
      const list = scope.querySelector('[data-filter-list="' + message.dataset.empty + '"]');
      message.hidden = dim === 'all' || Boolean(list && list.querySelector('[data-dim]:not([hidden])'));
    });
    placeMarkers();
  }

  buttons.forEach(button => button.addEventListener('click', () => {
    if (button.dataset.dim !== selected) apply(button.dataset.dim, true);
  }));
  document.getElementById('mode-professional').addEventListener('change', placeMarkers);
  const toast = document.createElement('div');
  toast.className = 'copy-status';
  toast.setAttribute('role', 'status');
  document.body.append(toast);
  let reset;
  scope.querySelectorAll('.copy-phrase,.copy-summary,.copy-recovery').forEach(button => {
    button.hidden = false;
    button.addEventListener('click', () => copyNoteText(button.previousElementSibling, ok => {
      clearTimeout(reset);
      toast.classList.toggle('above', button.getBoundingClientRect().bottom > innerHeight - 90);
      toast.classList.add('visible');
      NikkiMotion.status(toast, ok ? button.dataset.copied : button.dataset.select);
      reset = setTimeout(() => toast.classList.remove('visible'), 3000);
    }));
  });
  const info = scope.querySelector('.report-info');
  if (info) {
    document.addEventListener('keydown', event => {
      if (event.key === 'Escape' && info.open && info.contains(event.target)) {
        info.open = false;
        info.querySelector('summary').focus();
      }
    });
    document.addEventListener('click', event => {
      if (info.open && !info.contains(event.target) && matchMedia('(min-width:761px)').matches) info.open = false;
    });
  }
  function markSection() {
    scope.querySelectorAll('.toc a').forEach(a => {
      if (a.hash === location.hash) a.setAttribute('aria-current', 'location');
      else a.removeAttribute('aria-current');
    });
  }
  window.addEventListener('hashchange', markSection);
  markSection();
  scope.addEventListener('click', event => {
    const reason = event.target.closest('.reason > summary');
    if (reason && selected !== 'all') {
      const dim = reason.closest('.rank-row').dataset.dim;
      if (dim !== selected) apply(dim || 'all', true);
    }
    const link = event.target.closest('a[href^="#"]');
    if (!link || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const destination = document.getElementById(link.getAttribute('href').slice(1));
    if (!destination) return;
    const root = document.documentElement;
    root.classList.add('follow');
    if (destination.hidden) apply(destination.dataset.dim || 'all');
    const fold = destination.closest('details') || destination.querySelector('.detail-fold');
    if (fold) fold.open = true;
    requestAnimationFrame(() => {
      root.classList.remove('follow');
      NikkiMotion.play(destination, {boxShadow:'0 0 0 3px #9586ba77'}, {boxShadow:'0 0 0 7px transparent'}, 480);
    });
  });
  let frame;
  window.addEventListener('resize', () => {
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(placeMarkers);
  });
  let printState;
  window.addEventListener('beforeprint', () => {
    if (printState) return;
    printState = {dim: selected, closed: document.querySelectorAll('details:not([open])')};
    apply('all');
    printState.closed.forEach(fold => { fold.open = true; });
  });
  window.addEventListener('afterprint', () => {
    if (!printState) return;
    printState.closed.forEach(fold => { fold.open = false; });
    apply(printState.dim);
    printState = null;
  });
  scope.classList.add('interactive');
  apply('all');
})();
"""
