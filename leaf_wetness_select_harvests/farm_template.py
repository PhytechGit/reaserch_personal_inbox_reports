# JS kept out of any f-string to avoid brace doubling
JS_TEMPLATE = r"""
const D=__D__, META=__M__, SEASON=__S__;
const md=D.measured_daily, fd=D.forecast_daily, fh=D.forecast_hourly;
const fmtd=s=>{const x=new Date(s+'T00:00:00');return x.toLocaleDateString('en-AU',{weekday:'short',day:'numeric'});};
const mcEl=document.getElementById('mc'); if(mcEl) new Chart(mcEl,{type:'bar',
  data:{labels:md.map(r=>fmtd(r.date)),datasets:[{data:md.map(r=>r.wet_total),backgroundColor:md.map(r=>r.peak>=6?'#c0392b':'#1e88a8'),borderRadius:3}]},
  options:{animation:false,responsive:true,maintainAspectRatio:false,
    plugins:{legend:{display:false},tooltip:{enabled:false}},
    scales:{x:{grid:{display:false},ticks:{font:{size:9}}},
      y:{beginAtZero:true,suggestedMax:8,title:{display:true,text:'wet h/day',font:{size:9}},ticks:{font:{size:9}},grid:{color:'#eef2ee'}}}}});
function tier(r){ if(r.cont_wet_h>=6) return ['b-high','Wet-leaf risk'];
  if(r.cont_wet_h>0) return ['b-mod','Short wetness'];
  if(r.min_dpd_corr!=null && r.min_dpd_corr<=3.0) return ['b-mod','Marginal'];
  return ['b-low','Low']; }
document.getElementById('strip').innerHTML=fd.map(r=>{const t=tier(r);const x=new Date(r.date+'T00:00:00');
  return '<div class="day"><div class="d">'+x.toLocaleDateString('en-AU',{weekday:'short'})+'</div>'
   +'<div class="dd">'+x.getDate()+'</div><span class="badge '+t[0]+'">'+t[1]+'</span>'
   +'<div class="mini">cont <b>'+r.cont_wet_h+'h</b><br>DPD <b>'+(r.min_dpd_corr==null?'—':r.min_dpd_corr)+'</b><br>RH '
   +(r.rh_raw_max==null?'—':r.rh_raw_max)+'&rarr;<b>'+(r.rh_corr_max==null?'—':r.rh_corr_max)+'</b></div></div>';}).join('');
const flab=fh.map(r=> r.hour===0 ? fmtd(r.date) : (r.hour%6===0 ? r.hour+'h' : ''));
const fwet=fh.map(r=>r.wet?1:0); const frun=new Array(fwet.length).fill(0);
(function(){let i=0;while(i<fwet.length){if(fwet[i]){let j=i;while(j<fwet.length&&fwet[j])j++;for(let k=i;k<j;k++)frun[k]=j-i;i=j;}else i++;}})();
const fwetCol=fwet.map((w,i)=> w?(frun[i]>=6?'rgba(192,57,43,.28)':'rgba(30,136,168,.18)'):'rgba(0,0,0,0)');
new Chart(document.getElementById('fc'),{type:'line',data:{labels:flab,datasets:[
  {type:'line',yAxisID:'y',data:fh.map(r=>r.dpd_corr),borderColor:'#8e7cc3',fill:false,pointRadius:0,borderWidth:2,tension:.3},
  {type:'line',yAxisID:'y',data:fh.map(r=>r.dpd_raw),borderColor:'#c7bfe0',borderWidth:1.2,borderDash:[4,3],pointRadius:0,tension:.3},
  {type:'line',yAxisID:'y',data:fh.map(()=>1.8),borderColor:'#1e88a8',borderWidth:1.2,borderDash:[6,4],pointRadius:0},
  {type:'line',yAxisID:'y',data:fh.map(()=>2.2),borderColor:'#9bb0a3',borderWidth:1,borderDash:[3,3],pointRadius:0},
  {type:'bar',yAxisID:'yw',data:fwet,backgroundColor:fwetCol,barPercentage:1,categoryPercentage:1,borderWidth:0},
  {type:'bar',yAxisID:'yw',data:fh.map(r=>r.dew_fav?1:0),backgroundColor:'rgba(224,149,58,.13)',barPercentage:1,categoryPercentage:1,borderWidth:0}]},
  options:{animation:false,responsive:true,maintainAspectRatio:false,
    plugins:{legend:{display:false},tooltip:{enabled:false}},
    scales:{x:{grid:{display:false},ticks:{autoSkip:false,maxRotation:0,font:{size:7}}},
      yw:{display:false,min:0,max:1},
      y:{min:0,suggestedMax:8,title:{display:true,text:'DPD °C (lower=wetter)',font:{size:9}},ticks:{font:{size:9}},grid:{color:'#eef2ee'}}}}});
// ---- season-to-date daily leaf-wet hours (since 1 Sep) ----
(function(){
  const SY=SEASON.year, dr=SEASON.daily;
  const sc=document.getElementById('sc'); if(!sc||!dr.length) return;
  const mm=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  const lab=dr.map(r=>{const p=r[0].split('-');return (r[0].slice(-2)==='01')?mm[+p[0]-1]:'';});
  new Chart(sc,{type:'bar',data:{labels:lab,datasets:[
    {data:dr.map(r=>r[1]),backgroundColor:dr.map(r=>r[2]>=6?'#c0392b':'#1e88a8'),borderRadius:1,barPercentage:1,categoryPercentage:0.92}]},
    options:{animation:false,responsive:true,maintainAspectRatio:false,
      plugins:{legend:{display:false},tooltip:{enabled:false}},
      scales:{x:{grid:{display:false},ticks:{autoSkip:false,maxRotation:0,font:{size:8}}},
        y:{beginAtZero:true,suggestedMax:12,title:{display:true,text:'wet h/day',font:{size:9}},ticks:{font:{size:9}},grid:{color:'#eef2ee'}}}}});
})();
"""
