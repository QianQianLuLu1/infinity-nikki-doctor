"""Shared inline motion for the offline guide, reports and retest editor."""

# Keep the Open Props notice in each standalone HTML file. The two curves
# below are --ease-out-3 and --ease-3 from src/props.easing.css.
CSS = """
/*! Open Props 1.7.23 · MIT License
Copyright (c) 2021 Adam Argyle

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE. */
:root{--ease-out-3:cubic-bezier(0,0,.3,1);--ease-3:cubic-bezier(.25,0,.3,1);
--touch:150ms var(--ease-out-3);--move:220ms var(--ease-3)}
details>summary{border-radius:6px}
details>summary::-webkit-details-marker{display:none}
details>summary::after{content:"";width:6px;height:6px;flex-shrink:0;transform:rotate(45deg);border:solid currentColor;
border-width:0 1.5px 1.5px 0;margin:-3px 3px 0 auto}
details[open]>summary::after{transform:translateY(3px) rotate(225deg)}
@media (hover:hover) and (pointer:fine){
.rt-options label:hover{border-color:#b2677f}
.rt-actions button:hover{background:#79273f;color:white}
.rt-actions .rt-clear:hover{background:#fff1f4;color:#79273f}
}
:is(.rt-fields,.field-grid) :is(input,select):focus,#datetime:focus{border-color:#187663;box-shadow:0 0 0 3px #18766315}
:is(input,select)[aria-invalid=true],.option:has([aria-invalid=true]){
outline:2px solid #a63744!important;outline-offset:2px;border-color:#a63744!important;box-shadow:none!important}
@media screen and (pointer:coarse){
details>summary,.switch label,.filters button,.rt-actions button,.rt-options label,.copy-phrase,.review-links a{min-height:44px}
.review-links a{display:flex;align-items:center}
.tl-mark::after{content:"";position:absolute;inset:-8px -3px}
}
@media screen and (forced-colors:active){
.switch::before,.copy-status{outline:2px solid Highlight;outline-offset:-2px}
.option:has(:checked),.filters [aria-pressed=true],.toc [aria-current]{text-decoration:underline;text-underline-offset:.2em}
}
@media screen and (prefers-reduced-motion:no-preference){
@keyframes settle{from{opacity:.56;translate:0 5px}}
@keyframes bloom{from{opacity:.55;scale:.94}}
:where(button,.option,.rt-options label,.checklist label,.switch label,summary,a,input,select){
transition:color var(--touch),background-color var(--touch),border-color var(--touch),
box-shadow var(--touch),translate var(--touch),scale var(--touch)}
@media (hover:hover) and (pointer:fine){
:where(button:enabled,.option,.plan-jumps a,.review-links a):hover{translate:0 -1px}
}
:where(button:enabled,.option,.plan-jumps a,.review-links a):active{
translate:0 1px;scale:.985;transition-duration:90ms}
summary::after{transition:transform var(--move)}
@supports selector(details::details-content) and (transition-behavior:allow-discrete){
/* Delay hiding on the host. WebKit skips the exit on the pseudo-element. */
details[open]{--fold:visible}
details:not([open]){--fold:hidden;transition:--fold 0s 220ms allow-discrete}
details::details-content{
display:grid;grid-template:0fr/minmax(0,1fr);overflow:clip;overflow-clip-margin:6px;opacity:0;
content-visibility:var(--fold);transition:grid-template-rows var(--move),opacity var(--touch)}
details[open]::details-content{grid-template-rows:1fr;opacity:1}
@media(min-width:761px){.report-info::details-content{overflow:visible}}
details>div{min-height:0;min-width:0}
details:not([open])>div{pointer-events:none}
details:not([open])>div *{animation:none;transition:none}
}
}
@media print,(prefers-reduced-motion:reduce){
*,*::before,*::after{transition:none!important;animation:none!important}
details::details-content{transition:none!important}
}
.printing *,.printing *::before,.printing *::after{transition:none!important;animation:none!important}
.printing details::details-content{transition:none!important}
"""


JS = r"""
const NikkiMotion=(()=>{
  const media=matchMedia("screen and (prefers-reduced-motion:no-preference)");
  const active=new Map();
  const enabled=()=>media.matches && !!Element.prototype.animate && !document.documentElement.classList.contains("printing");
  function stop(){
    for(const a of active.values())a.cancel();
    active.clear();
  }
  if(media.addEventListener)media.addEventListener("change",stop);
  else media.addListener(stop);
  // A closing disclosure is still rendered. Skip it when tabbing until it settles.
  document.addEventListener("keydown",e=>{
    if(e.key!=="Tab"||!enabled()||!document.getAnimations)return;
    for(const a of document.getAnimations()){
      if(a.transitionProperty!=="--fold")continue;
      const body=a.effect.target.lastElementChild;
      body.inert=true;
      const release=()=>{body.inert=false};
      a.finished.then(release,release);
    }
  },true);
  window.addEventListener("beforeprint",()=>{
    stop();
    document.documentElement.classList.add("printing");
  });
  window.addEventListener("afterprint",()=>{
    requestAnimationFrame(()=>document.documentElement.classList.remove("printing"));
  });
  function cancel(el){
    const a=active.get(el);
    if(a){a.cancel();active.delete(el)}
  }
  function play(el,from,to,ms){
    if(!enabled())return;
    if(active.has(el)){
      const style=getComputedStyle(el);
      for(const key of Object.keys(from))from[key]=style[key];
      cancel(el);
    }
    const a=el.animate([from,to],{duration:ms,easing:"cubic-bezier(0,0,.3,1)"});
    active.set(el,a);
    a.onfinish=a.oncancel=()=>{if(active.get(el)===a)active.delete(el)};
  }
  function enter(el,x=0,y=4,ms=200){
    play(el,{opacity:.55,translate:x+"px "+y+"px"},{opacity:1,translate:"0 0"},ms);
  }
  function resize(box,change){
    if(!enabled()||!box.isConnected)return change();
    const before=box.getBoundingClientRect().height;
    cancel(box);
    change();
    const after=box.getBoundingClientRect().height;
    const frame=h=>({height:h+"px",overflow:"clip"});
    if(before!==after&&Math.abs(before-after)<innerHeight)play(box,frame(before),frame(after),220);
  }
  function status(el,value){
    el.textContent=value;
    if(value)enter(el,0,3,150);
  }
  return {play,enter,resize,status,stop};
})();

let copyRequest=0;
async function copyNoteText(node,done){
  const request=++copyRequest, text=node.textContent;
  let copied=true;
  try{await navigator.clipboard.writeText(text)}catch{copied=false}
  if(request!==copyRequest||!node.isConnected||node.textContent!==text||
     node.closest("details:not([open])")||!node.parentElement.getClientRects().length)return;
  if(!copied){
    const range=document.createRange(), selection=window.getSelection();
    const label=node.hidden && node.nextElementSibling?.querySelector("span")?.firstChild;
    const start=label?label.data.indexOf(text):-1;
    if(start>=0){
      range.setStart(label,start);
      range.setEnd(label,start+text.length);
    }else{
      node.hidden=false;
      range.selectNodeContents(node);
    }
    selection.removeAllRanges();
    selection.addRange(range);
  }
  done(copied);
}
"""
