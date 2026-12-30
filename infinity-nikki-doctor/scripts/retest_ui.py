"""One offline feedback editor for the guide and HTML reports, with no storage or commands."""
import json

from scripts.diagnosis_summary import CHANGES, OUTCOMES
from scripts.scene_guidance import SCENES


def report_editor(report, lang):
    plan = report.get("repair_plan") or {}
    scope = (report.get("analysis") or {}).get("scope") or {}
    ready = (plan.get("purpose") == "windows_repair" and plan.get("status") == "completed"
             and (report.get("repair_outcome") or {}).get("state") == "verified")
    if ((plan.get("purpose") != "diagnosis" and not ready) or scope.get("system_stop") or scope.get("fatal_hardware_error")
            or "incident_choices" in report.get("analysis", {}) or not (report.get("redaction") or {}).get("applied")):
        return ""
    en = lang == "en"
    title = "Record a retest" if en else "填写复测反馈"
    fallback = ("Copy into chat · Changed [ ], scene [ ], same scene [ ], version [ ], start and time zone [ ], minutes [ ], runs [ ], outcome [ ]."
                if en else "可复制到对话填写　改动［ ］　场景［ ］　是否同场景［ ］　版本［ ］　开始时间与时区［ ］　分钟数［ ］　次数［ ］　结果［ ］")
    return (f'<details class="retest-card"><summary>{title}</summary>'
            f'<div id="retest-editor"><p>{fallback}</p></div></details>')


CSS = """
.retest-card{background:#fff;border:1px solid #e7d9d9;border-radius:16px;padding:16px 20px;margin:16px 0}
.retest-card>summary{cursor:pointer;font-size:16px;color:#893950;font-weight:650}
#retest-editor{display:flow-root}
#retest-editor>:first-child{margin-top:14px}
.rt-form{font-size:15px;color:#382e34;max-width:100%;min-width:0}
.rt-form p{font-size:14px;line-height:1.65;color:#685961;margin:6px 0 12px}
.rt-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:12px 0}
.rt-fields .rt-start{grid-column:1/-1}
.rt-fields label[hidden],.rt-form [hidden]{display:none!important}
.rt-more{margin-top:10px}
.rt-more>summary{display:flex;align-items:center;width:fit-content;gap:9px;list-style:none;
cursor:pointer;color:#893950;font-size:14px;padding-block:5px}
.rt-more .rt-options{padding:6px 2px 2px}
@media(max-width:540px){.rt-fields{grid-template-columns:1fr}}
.rt-fields{align-content:start;overflow-clip-margin:7px}
.rt-fields label{display:grid;gap:5px;min-width:0;font-size:14px;font-weight:600}
.rt-fields input,.rt-fields select{box-sizing:border-box;width:100%;min-width:0;max-width:100%;min-height:44px;
border:1px solid #bfaeb4;background:#fff;border-radius:9px;padding:8px 10px;color:#362f32;font:inherit;font-weight:400}
.rt-form fieldset{border:none;margin:14px 0;padding:0;min-width:0}
.rt-form legend{font-weight:600;padding:0;margin-bottom:9px}
.rt-options{display:flex;flex-wrap:wrap;gap:6px}
.rt-options label{display:flex;align-items:center;gap:7px;cursor:pointer;border:1px solid #e7d9d9;
border-radius:9px;padding:7px 10px;font-size:14px;min-height:38px}
.rt-options label:has(:checked){background:#faeaee;border-color:#973753}
.rt-options input{margin:0;width:16px;height:16px;accent-color:#973753}
.rt-form :focus-visible{outline:3px solid #187663;outline-offset:3px}
.rt-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:12px 0 0}
.rt-actions button{background:#933754;border:1px solid #933754;color:white;min-height:42px;
font:inherit;padding:8px 16px;border-radius:10px;cursor:pointer}
.rt-actions .rt-clear{background:none;color:#82364e}
.rt-output{display:flow-root}
.rt-form pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;padding:14px;border-radius:12px;
background:#fbf5f4;user-select:all;margin-bottom:0}
.rt-form .rt-warning{color:#186658;margin:9px 0 0}
.rt-form .rt-warning.error{color:#982f35}
.rt-form .rt-warning:empty{display:none}
@media print{.retest-card{display:none!important}}
"""


JS = r"""
const NikkiRetest = (() => {
  const catalog = __CATALOG__;
  function el(tag, text, cls) {
    const n = document.createElement(tag);
    if (text) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function localStamp(value) {
    if (!value) return "";
    const date = new Date(value);
    if (!Number.isFinite(date.valueOf()) || date.valueOf() > Date.now()) return "";
    const pad = n => String(Math.abs(Math.trunc(n))).padStart(2, "0");
    const roundtrip = date.getFullYear()+"-"+pad(date.getMonth()+1)+"-"+pad(date.getDate())+
        "T"+pad(date.getHours())+":"+pad(date.getMinutes());
    if (value !== roundtrip) return "";
    const off = -date.getTimezoneOffset();
    return value+":00"+(off<0?"-":"+")+pad(off/60)+":"+pad(off%60);
  }
  function validVersion(value){
    return !value || /^[0-9]{1,5}(?:\.[0-9]{1,5}){1,4}$/.test(value);
  }
  function note(x, lang) {
    const t = (zh, en) => lang ? en : zh;
    const changes = Object.keys(catalog.changes).filter(k => x[k]).map(k => catalog.changes[k][lang]);
    const parts = [t("暖暖诊所 · 复测反馈", "Nikki Doctor · Retest feedback"),
      t("本次改动　", "Changes  ")+(changes.join(t("、",", ")) || t("未说明","Unspecified")),
      t("游戏场景　", "Scene  ")+catalog.scenes[x.scene || "unknown"][lang],
      t("同一场景　", "Same scene  ")+(x.same==="yes"?t("是","Yes"):x.same==="no"?t("否","No"):t("不确定","Unsure"))];
    if (x.version) parts.push(t("游戏版本　","Game version  ")+x.version);
    if (x.result!=="not_tested") {
      parts.push(t("当地开始时间　","Local start  ")+localStamp(x.start),
        x.minutes+t(" 分钟，"," min, ")+x.runs+t(" 次"," runs"));
    }
    parts.push(t("复测结果　","Result  ")+catalog.outcomes[x.result][lang]);
    if(x.result==="not_tested"){
      parts.push(t("只记录当前进度，请勿计为一次复测或另存摘要。","This is a progress note only. Do not count a retest or save a summary."));
    }else{
      if (changes.length>1) parts.push(t("同时做了多项改动，无法确定哪项有效。","Multiple changes prevent attributing the outcome to one step."));
      parts.push(t("请和上次记录对比，只用本次反馈。先不要另存摘要。","Compare with the previous record using this feedback only. Do not save a new summary yet."));
    }
    return parts.join("\n");
  }
  function mount(root, lang, x) {
    const t = (zh, en) => lang ? en : zh;
    const box=el("div",null,"rt-form"), grid=el("div",null,"rt-fields"), fields={};
    const warning=el("p",null,"rt-warning");
    warning.id="rt-warning";
    warning.setAttribute("role","status");
    root.replaceChildren(box);
    box.append(el("p",t("只填实际改动和本地时间。另存摘要需明确要求。已开启健康档案时会自动记录，可要求本次跳过。",
      "Use actual changes and local time. Exports require a separate request. If history is on, you can ask to skip it this time.")));
    const group=el("fieldset"), options=el("div",null,"rt-options");
    const common=["rt_off","texture_down","shadow_down","overlay_off","cache_clean","verify_files"];
    const more=el("details",null,"rt-more"), extra=el("div",null,"rt-options");
    const fold=el("div");fold.append(extra);
    more.append(el("summary",t("其他改动","More changes")),fold);
    group.append(el("legend",t("这次改了什么？可多选","What changed? Select all that apply.")),options,more);
    for (const key of new Set([...common,...Object.keys(catalog.changes)])) {
      const control=el("input"), label=el("label");
      control.type="checkbox";control.value=key;control.checked=!!x[key];control.autocomplete="off";
      control.addEventListener("input",()=>x[key]=control.checked);
      label.append(control,document.createTextNode(catalog.changes[key][lang]));
      (common.includes(key)?options:extra).append(label);
      if(!common.includes(key)&&x[key])more.open=true;
    }
    box.append(group,grid);
    function field(key,title,type,values,limit) {
      const row=el("label",title,"rt-"+key), field=el(values?"select":"input");
      field.id="rt-"+key;field.autocomplete="off";
      if(values) {
        field.add(new Option(t("请选择","Choose…"),""));
        for(const [k,labels] of Object.entries(values))field.add(new Option(labels[lang],k));
      } else {
        field.type=type;
        if(limit){field.min="1";field.max=String(limit);field.step="1";field.inputMode="numeric";}
      }
      field.value=x[key]||"";
      field.addEventListener("input",()=>{
        x[key]=field.value;
        if(key==="result" && fields.start.parentElement.hidden!==(x.result==="not_tested"))
          NikkiMotion.resize(grid,refresh);
      });
      row.append(field);grid.append(row);fields[key]=field;
    }
    field("scene",t("复测场景","Retest scene"),null,catalog.scenes);
    field("same",t("和上次场景相同吗？","Same scene as before?"),null,
          {yes:["是","Yes"],no:["否","No"],unknown:["不确定","Unsure"]});
    field("version",t("游戏版本（选填）","Game version (optional)"),"text");
    fields.version.placeholder=t("例如 3.0","For example, 3.0");fields.version.maxLength=29;
    field("result",t("实际结果","Outcome"),null,catalog.outcomes);
    field("start",t("开始时间（本地）","Local start time"),"datetime-local");
    field("minutes",t("游玩时长（分钟）","Duration (minutes)"),"number",null,10080);
    field("runs",t("测试次数","Number of runs"),"number",null,500);
    const reminder=el("p",t("出现蓝屏、意外重启或断电时，请暂停复测并联系设备支持。","Pause testing after a system crash, unexpected restart or power loss. Contact device support."));
    box.append(reminder,warning);
    function refresh(){
      for (const k of ["start","minutes","runs"])fields[k].parentElement.hidden=x.result==="not_tested";
    }
    refresh();
    box.addEventListener("input",()=>{
      warning.textContent="";warning.classList.remove("error");
      for(const f of box.querySelectorAll("[aria-invalid]")){
        f.removeAttribute("aria-invalid");f.removeAttribute("aria-describedby");
      }
    });
    function invalid(key, zh, en) {
      warning.classList.add("error");
      NikkiMotion.status(warning,t(zh,en));
      fields[key].setAttribute("aria-invalid","true");
      fields[key].setAttribute("aria-describedby",warning.id);
      fields[key].focus();
      return false;
    }
    function valid(){
      if(!x.result)return invalid("result","请选择实际结果，尚未测试也可以说明。","Choose an outcome, including Not retested if appropriate.");
      if(!validVersion(x.version))
        return invalid("version","版本号请只填数字和点，或留空。","Use numbers and dots for the version, or leave it blank.");
      if(x.result==="not_tested")return true;
      if(!localStamp(x.start))return invalid("start","请填写实际的本地开始时间。","Enter a valid local start time in the past.");
      for(const k of ["minutes","runs"]){
        if(!/^[1-9]\d*$/.test(x[k]||"")||!fields[k].validity.valid)
          return invalid(k,"请核对分钟数（1–10080）和次数（1–500）。","Check duration (1–10080 min) and runs (1–500).");
      }
      if(new Date(x.start).valueOf()+Number(x.minutes)*60000>Date.now())
        return invalid("minutes","所填时段尚未结束，请核对时长。","The recorded interval has not ended yet. Check the duration.");
      return true;
    }
    return {valid,box,warning};
  }
  function report(editor, lang) {
    const data={}, {valid,box,warning}=mount(editor,lang,data);
    const t=(zh,en)=>lang?en:zh;
    const review=el("button",t("预览反馈","Review feedback"),"rt-review");
    const clear=el("button",t("清空","Clear"),"rt-clear");
    const copy=el("button",t("复制反馈","Copy feedback"),"rt-copy");
    const text=el("pre",null,"rt-preview"), buttons=el("div",null,"rt-actions");
    for(const b of [review,clear,copy])b.type="button";
    text.hidden=copy.hidden=true;
    const preview=el("div",null,"rt-output");
    preview.append(text);
    box.addEventListener("input",()=>{
      if(!text.hidden)NikkiMotion.resize(preview,()=>{text.hidden=copy.hidden=true;text.textContent=""});
    });
    review.addEventListener("click",()=>{
      if(!valid())return;
      NikkiMotion.resize(preview,()=>{
        text.textContent=note(data,lang);text.hidden=copy.hidden=false;
      });
      NikkiMotion.enter(text);
      NikkiMotion.status(warning,t("核对后复制到对话。","Check the text and copy it to chat."));
    });
    clear.addEventListener("click",()=>{
      NikkiMotion.resize(editor,()=>report(editor,lang));
      editor.querySelector("input").focus();
      NikkiMotion.enter(editor.firstElementChild);
    });
    copy.addEventListener("click",()=>{
      if(text.hidden || !valid() || text.textContent!==note(data,lang))return;
      copyNoteText(text,ok=>NikkiMotion.status(warning,ok
        ?t("已复制，粘贴到暖暖诊所对话即可。","Copied. Paste into Nikki Doctor chat.")
        :t("文字已选中，请手动复制。","Text selected. Copy manually.")));
    });
    buttons.append(review,copy,clear);box.append(preview,buttons);
  }
  return {mount,report,note,localStamp,validVersion};
})();
""".replace("__CATALOG__", json.dumps(
    {"scenes": SCENES, "changes": CHANGES, "outcomes": OUTCOMES}, ensure_ascii=False,
    separators=(",", ":")).replace("<", r"\u003c"))
