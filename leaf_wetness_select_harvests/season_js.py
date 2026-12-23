SEASON_JS = r"""
const $=s=>document.querySelector(s);
const MONTHS=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const C={teal:'#1e88a8',tealSoft:'rgba(30,136,168,.15)',green:'#2e7d32',rain:'#4a90d9',amber:'#e0953a',risk:'#c0392b',
         fRisk:'#e58b7f',fWet:'#9ccfdd',fcLine:'#7a8a80',grid:'#eef2ee',muted:'#9bb0a3'};
const YR=S.year;
function rows(aid){return (S.farms[aid]?S.farms[aid].daily:[]).map(r=>({date:YR+'-'+r[0],wet:r[1],peak:r[2],rain:r[3],valid:r[4],exp:r[5]}));}
function frows(aid){return (S.farms[aid]&&S.farms[aid].fdaily?S.farms[aid].fdaily:[]).map(r=>({date:YR+'-'+r[0],wet:r[1],peak:r[2],rain:r[3]}));}
const ALL=Object.keys(S.farms);
const sel=$('#farm');
sel.innerHTML='<option value="ALL">All farms — joint summary</option>'+S.farm_order.map(([a,n])=>`<option value="${a}">${n}</option>`).join('');
const HASFC = !!S.fc_start;
const TOMAX = HASFC ? S.fc_end : YR+'-'+S.as_of.slice(5);
$('#from').value=S.season_start; $('#from').min=S.season_start; $('#from').max=TOMAX;
$('#to').value=TOMAX; $('#to').min=S.season_start; $('#to').max=TOMAX;
let VIEW='day';
function inRange(d,a,b){return d>=a&&d<=b;}
function mondayOf(iso){const p=iso.split('-').map(Number);const dt=new Date(Date.UTC(p[0],p[1]-1,p[2]));const dow=(dt.getUTCDay()+6)%7;dt.setUTCDate(dt.getUTCDate()-dow);return dt.toISOString().slice(0,10);}
function fmtDay(iso){const p=iso.split('-').map(Number);const dt=new Date(Date.UTC(p[0],p[1]-1,p[2]));return dt.getUTCDate()+' '+MONTHS[dt.getUTCMonth()];}
function dayOffset(iso){const p=iso.split('-').map(Number);return Math.round((Date.UTC(p[0],p[1]-1,p[2])-Date.UTC(YR,8,1))/86400000);}
function addDays(iso,n){const p=iso.split('-').map(Number);return new Date(Date.UTC(p[0],p[1]-1,p[2]+n)).toISOString().slice(0,10);}
const FCSTART_IDX = HASFC ? dayOffset(S.fc_start)*24 : 1e12;
function runLenMap(aid){const m={};(S.farms[aid].wet_runs||[]).forEach(r=>{for(let k=0;k<r[1];k++)m[r[0]+k]=r[1];});
  (S.farms[aid].fruns||[]).forEach(r=>{for(let k=0;k<r[1];k++)m[r[0]+k]=r[1];});return m;}
// when switching to the hourly (day) view for one farm, focus on the last measured week + the forecast week
function dayFocus(){ if(VIEW==='day' && sel.value!=='ALL'){
  const to=TOMAX; let from=addDays(YR+'-'+S.as_of.slice(5),-6); if(from<S.season_start)from=S.season_start;
  $('#to').value=to;$('#from').value=from;} }

let chart;
function setTiles(a){$('#tiles').innerHTML=a.map(t=>`<div class="tile"><div class="v">${t[0]}<small> ${t[1]}</small></div><div class="l">${t[2]}</div></div>`).join('');}

// dashed "today / forecast starts" divider between the last measured bucket and the first forecast bucket
const fcDivider={id:'fcdiv',afterDraw(c){
  const o=c.config.options.plugins.fcdiv||{}; const bx=o.boundary; if(bx==null||bx<0)return;
  const xs=c.scales.x, top=c.chartArea.top, bot=c.chartArea.bottom;
  let x; if(bx<=0){x=c.chartArea.left;} else {x=(xs.getPixelForValue(bx-1)+xs.getPixelForValue(bx))/2;}
  const ctx=c.ctx; ctx.save();
  ctx.setLineDash([4,3]); ctx.strokeStyle=C.fcLine; ctx.lineWidth=1.2;
  ctx.beginPath(); ctx.moveTo(x,top); ctx.lineTo(x,bot); ctx.stroke();
  ctx.setLineDash([]); ctx.fillStyle=C.fcLine; ctx.font='600 10px -apple-system,Segoe UI,Roboto,sans-serif';
  ctx.textAlign='left'; if(x < c.chartArea.right-70) ctx.fillText('forecast →', x+4, top+10);
  ctx.restore(); }};

function renderHourly(aid,a,b){
  const RL=runLenMap(aid);
  const dates=[]; let d=a; while(d<=b){dates.push(d);d=addDays(d,1);} const nDays=dates.length;
  const hstep = nDays<=2?3 : nDays<=8?6 : nDays<=31?12 : 0;
  let labels=[],meta=[],mRisk=[],mWet=[],fRisk=[],fWet=[]; let fcBoundary=null;
  dates.forEach(dt=>{const off=dayOffset(dt);
    for(let h=0;h<24;h++){const idx=off*24+h;const rl=RL[idx]||0;const w=rl>0; const isFc=idx>=FCSTART_IDX;
      if(isFc&&fcBoundary==null)fcBoundary=labels.length;
      mRisk.push(!isFc&&w&&rl>=6?1:0); mWet.push(!isFc&&w&&rl<6?1:0);
      fRisk.push(isFc&&w&&rl>=6?1:0);  fWet.push(isFc&&w&&rl<6?1:0);
      meta.push({dt,h,rl,fc:isFc});
      let lab=''; if(h===0)lab=fmtDay(dt); else if(hstep && h%hstep===0)lab=h+'h';
      labels.push(lab);}});
  let totM=0,totF=0,bestF=0,curF=0,riskF=0;
  meta.forEach(m=>{ if(m.rl>0){ if(m.fc){totF++;curF++;bestF=Math.max(bestF,curF);if(m.rl>=6)riskF++;} else {totM++;curF=0;} } else curF=0; });
  setTiles([[totM,'h','measured wet-h in view'],[totF,'h','forecast wet-h (coming wk)'],
            [bestF,'h','forecast longest spell'],[riskF,'h','forecast ≥6 h-run hours']]);
  $('#ctitle').textContent=S.farms[aid].name+'  ·  '+a+' → '+b+'  ·  hourly  ·  solid = measured, outlined = forecast';
  const fb={borderColor:'rgba(0,0,0,.30)',borderWidth:1};
  const ds=[
    {label:'measured ≥6 h (risk)',data:mRisk,backgroundColor:C.risk,barPercentage:1,categoryPercentage:1,borderWidth:0,stack:'w'},
    {label:'measured wet',data:mWet,backgroundColor:C.teal,barPercentage:1,categoryPercentage:1,borderWidth:0,stack:'w'},
    {label:'forecast ≥6 h (risk)',data:fRisk,backgroundColor:C.fRisk,barPercentage:1,categoryPercentage:1,stack:'w',...fb},
    {label:'forecast wet',data:fWet,backgroundColor:C.fWet,barPercentage:1,categoryPercentage:1,stack:'w',...fb}];
  if(chart)chart.destroy();
  chart=new Chart($('#chart'),{type:'bar',data:{labels,datasets:ds},plugins:[fcDivider],options:{responsive:true,maintainAspectRatio:false,animation:false,
    plugins:{legend:{display:true,position:'bottom',labels:{boxWidth:12,font:{size:10}}},fcdiv:{boundary:fcBoundary},
      tooltip:{filter:i=>i.raw>0,callbacks:{title:i=>{const m=meta[i[0].dataIndex];return fmtDay(m.dt)+' '+String(m.h).padStart(2,'0')+':00'+(m.fc?' (forecast)':'');},
        label:i=>{const m=meta[i.dataIndex];return 'leaf wet · in a '+m.rl+' h run'+(m.rl>=6?' (risk)':'');}}}},
    scales:{x:{stacked:true,grid:{display:false},ticks:{autoSkip:nDays>16,maxRotation:0,maxTicksLimit:nDays>16?24:120,font:{size:8}}},
      y:{stacked:true,display:false,min:0,max:1}}}});
}

// aggregate measured + forecast daily rows into day/week/month buckets, keeping the two origins separate
function aggMF(mrows,frws,a,b){
  const m=new Map();
  function key(r){ if(VIEW==='week')return [mondayOf(r.date),'w/'+fmtDay(mondayOf(r.date))];
    if(VIEW==='month')return [r.date.slice(0,7),MONTHS[+r.date.slice(5,7)-1]];
    return [r.date,fmtDay(r.date)]; }
  function add(rws,isFc){rws.forEach(r=>{ if(!inRange(r.date,a,b))return; const [k,lab]=key(r);
    if(!m.has(k))m.set(k,{lab,wetM:0,wetF:0,rain:0,wetdays:0,peak:0,hasFc:false});
    const o=m.get(k); if(isFc){o.wetF+=r.wet; if(r.wet>0)o.hasFc=true;} else o.wetM+=r.wet;
    o.rain+=r.rain; if(r.wet>0)o.wetdays++; o.peak=Math.max(o.peak,r.peak); });}
  add(mrows,false); add(frws,true); return m;
}

function render(){
  const a=$('#from').value,b=$('#to').value;
  const aid=sel.value, isAll=aid==='ALL';
  if(!isAll && VIEW==='day'){ renderHourly(aid,a,b); return; }
  let labels=[],wetM=[],wetF=[],second=[],rain=[],fcBoundary=null;
  let statWet=0,statWetF=0,statWetDays=0,statPeak=0,wettest={lab:'—',v:0},title='';
  if(!isAll){
    const m=aggMF(rows(aid),frows(aid),a,b); const keys=[...m.keys()].sort();
    keys.forEach(k=>{const o=m.get(k); if(o.hasFc&&fcBoundary==null)fcBoundary=labels.length;
      labels.push(o.lab);wetM.push(o.wetM);wetF.push(o.wetF);rain.push(Math.round(o.rain*10)/10);
      statWet+=o.wetM; statWetF+=o.wetF; statWetDays+=o.wetdays; statPeak=Math.max(statPeak,o.peak);
      if((o.wetM+o.wetF)>wettest.v)wettest={lab:o.lab,v:o.wetM+o.wetF};});
    title=S.farms[aid].name;
    setTiles([[statWet,'h','measured wet-h'],[statWetF,'h','forecast wet-h'],[statPeak,'h','longest daily spell'],[wettest.v,'h','wettest '+VIEW+' ('+wettest.lab+')']]);
  } else {
    const per=new Map();
    ALL.forEach(aid2=>{const m=aggMF(rows(aid2),frows(aid2),a,b);
      m.forEach((o,k)=>{ if(!per.has(k))per.set(k,{lab:o.lab,sumM:0,sumF:0,wf:0,hasFc:false});
        const p=per.get(k);p.sumM+=o.wetM;p.sumF+=o.wetF;if((o.wetM+o.wetF)>0)p.wf++;if(o.hasFc)p.hasFc=true;});});
    const keys=[...per.keys()].sort();
    keys.forEach(k=>{const p=per.get(k); if(p.hasFc&&fcBoundary==null)fcBoundary=labels.length;
      labels.push(p.lab);wetM.push(Math.round(p.sumM/ALL.length*10)/10);wetF.push(Math.round(p.sumF/ALL.length*10)/10);second.push(p.wf);
      if(((p.sumM+p.sumF)/ALL.length)>wettest.v)wettest={lab:p.lab,v:Math.round((p.sumM+p.sumF)/ALL.length*10)/10};});
    const tots=ALL.map(aid2=>rows(aid2).concat(frows(aid2)).filter(r=>inRange(r.date,a,b)).reduce((s,r)=>s+r.wet,0));
    const avgTot=Math.round(tots.reduce((s,x)=>s+x,0)/ALL.length);
    const maxFarm=S.farm_order[tots.indexOf(Math.max(...tots))];
    title='All farms — joint summary';
    setTiles([[avgTot,'h','avg wet-h / farm'],[ALL.length,'','farms'],[Math.max(...tots),'h','wettest farm: '+maxFarm[1]],[wettest.v,'h','wettest '+VIEW+' ('+wettest.lab+')']]);
  }
  $('#ctitle').textContent=title+'  ·  '+a+' → '+b+'  ·  '+(VIEW==='day'?'daily':VIEW)+(HASFC?'  ·  solid = measured, light = forecast':'');
  const ds=[
    {type:'bar',label:isAll?'measured mean wet h':'measured wet h',data:wetM,backgroundColor:C.teal,borderRadius:2,order:3,yAxisID:'y',stack:'w'},
    {type:'bar',label:isAll?'forecast mean wet h':'forecast wet h',data:wetF,backgroundColor:C.fWet,borderColor:'rgba(0,0,0,.28)',borderWidth:1,borderRadius:2,order:3,yAxisID:'y',stack:'w'}];
  if(isAll) ds.push({type:'line',label:'farms with wetness',data:second,borderColor:C.amber,backgroundColor:C.amber,borderWidth:1.6,pointRadius:0,tension:.25,order:1,yAxisID:'y2'});
  else ds.push({type:'line',label:'rain mm',data:rain,borderColor:C.rain,borderWidth:1.3,pointRadius:0,tension:.25,order:1,yAxisID:'y2'});
  const cfg={data:{labels,datasets:ds},plugins:[fcDivider],options:{responsive:true,maintainAspectRatio:false,animation:false,
    interaction:{mode:'index',intersect:false},
    plugins:{legend:{display:true,position:'bottom',labels:{boxWidth:12,font:{size:10}}},fcdiv:{boundary:fcBoundary},tooltip:{callbacks:{title:i=>i[0].label}}},
    scales:{x:{stacked:true,grid:{display:false},ticks:{autoSkip:true,maxRotation:0,maxTicksLimit:24,font:{size:10}}},
      y:{stacked:true,beginAtZero:true,title:{display:true,text:isAll?'mean wet h / farm':'wet hours',font:{size:10}},grid:{color:C.grid}},
      y2:{beginAtZero:true,position:'right',grid:{display:false},title:{display:true,text:isAll?'# farms':'rain mm',font:{size:10}},
         max:isAll?ALL.length:undefined,ticks:{font:{size:10}}}}}};
  if(chart)chart.destroy(); chart=new Chart($('#chart'),cfg);
}
document.querySelectorAll('#viewseg button').forEach(b=>b.addEventListener('click',e=>{
  document.querySelectorAll('#viewseg button').forEach(x=>x.classList.remove('on'));e.target.classList.add('on');VIEW=e.target.dataset.v;
  if(VIEW==='day')dayFocus(); render();}));
sel.addEventListener('change',()=>{ dayFocus(); render(); });
['#from','#to'].forEach(s=>$(s).addEventListener('change',render));
render();
"""
