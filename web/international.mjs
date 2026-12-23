import { element, get, setOptions } from './series.mjs';

const links = {
  chile: 'https://si3.bcentral.cl/Search/Buscar/Index/?st=F022.TPM.TIN.D001.NO.Z.D',
  turkiye: 'https://evds3.tcmb.gov.tr/',
  repo: 'https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB%2BEN/Main%2BMenu/Core%2BFunctions/Monetary%2BPolicy/Central%2BBank%2BInterest%2BRates/1%2BWeek%2BRepo',
};
const labels = {
  chile: 'Chile · target', canada: 'Canada · target',
  turkiye: 'Türkiye · funding', repo: 'One-week repo',
};
const warnings = {
  missing:'Access not configured', rejected:'Access rejected', quota:'Request limit reached',
  upstream:'Source unavailable', invalid:'Could not verify the response',
};
const stamp = s => s?.slice(0,16).replace('T',' ') + ' UTC';
const pct = v => v.toLocaleString('en-CA',{minimumFractionDigits:2,maximumFractionDigits:6})+'%';
const points = n => (n>0?'+':'') + n.toLocaleString('en-CA',{maximumFractionDigits:2})+' bp';
const day = s => new Date(s+'T00:00:00Z').toLocaleDateString('en-GB',{dateStyle:'medium',timeZone:'UTC'});
const iso = value => typeof value === 'string' && /^\d{4}-\d\d-\d\d$/.test(value) &&
  Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0,10) === value;

function checked(row) {
  if (!row || !Array.isArray(row.observations) || !Number.isFinite(Date.parse(row.checkedAt))
    || (row.status !== 'ok' && !Object.hasOwn(warnings,row.status))
    || (row.status === 'ok') !== (row.lastSuccessAt === row.checkedAt)
    || (row.lastSuccessAt !== null) !== !!row.observations.length
    || (row.lastSuccessAt && !(Date.parse(row.lastSuccessAt) <= Date.parse(row.checkedAt))))
    throw Error('Invalid check');
  let previous = '';
  for (const [d,rate] of row.observations) {
    if (!iso(d) || d <= previous || !Number.isFinite(rate) || rate < -10 || rate > 250)
      throw Error('Invalid observations');
    previous = d;
  }
  return row;
}

export function pairs(mode, world, canada) {
  const chile = mode === 'chile';
  const daily = checked(world[mode]);
  const changes = chile ? [] : checked(world.repo).observations;
  const target = chile ? new Map(canada.dates.map((d,i)=>[d,canada.tracks.V39079.data[i]])) : null;
  const output = [];
  let index = -1;
  for (const [d,a] of daily.observations) {
    // Only the official rate-change table defines a standing setting. Never
    // carry across a missing Valet, Chilean or Turkish daily observation.
    while (index+1 < changes.length && changes[index+1][0] <= d) index++;
    if (!chile && (!world.repo.lastSuccessAt ||
        d > new Date(Date.parse(world.repo.lastSuccessAt)+3*3600000).toISOString().slice(0,10))) continue;
    const b = chile ? target.get(d) : changes[index]?.[1];
    if (Number.isFinite(b)) {
      const gap = Math.round((a-b)*10000)/100;
      output.push({ d, a, b, gap, applied:chile ? d : changes[index][0] });
    }
  }
  return output;
}

export function widest(rows) {
  return rows.reduce((best,row,i)=>Math.abs(row.gap)>=Math.abs(rows[best].gap)?i:best,0);
}

export function previousChange(rows, i) {
  for (let j=i-1; j>0; j--) if (rows[j].gap!==rows[j-1].gap) return j;
  return 0;
}

function plot(rows) {
  const svg = get('world-bars');
  const gaps = rows.map(r=>r.gap);
  const high = Math.max(0,...gaps), low = Math.min(0,...gaps);
  const scale = 150 / (high-low || 1);
  const base = high===low ? 80 : 5+high*scale;
  const width = 1000/rows.length;
  const svgItem = (name, attrs) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg',name);
    for (const [key,val] of Object.entries(attrs)) node.setAttribute(key,val);
    svg.append(node);
    return node;
  };
  svg.replaceChildren();
  svgItem('path',{d:'M0,'+base+' H1000',stroke:'#54726c','stroke-width':2});
  rows.forEach(({gap},i)=>{
    const height = Math.abs(gap)*scale;
    svgItem('rect',{x:i*width,y:gap>0?base-height:base,width:width,height,
      fill:gap>0?'#107064':'#ad4e23'});
  });
  const cursor = svgItem('line',{y1:0,y2:160,stroke:'#212425','stroke-width':3});
  const marker = svgItem('circle',{r:8,stroke:'#fff',fill:'#212425','stroke-width':2});
  get('world-axis').textContent = high===low ? 'The two rates matched on every comparable day.' :
    'Gap from '+points(low)+' to '+points(high)+' · '+(low===0?'The first rate was never lower.':
      high===0?'The first rate was never higher.':'Above zero means the first rate was higher.');
  get('world-start').textContent = day(rows[0].d);
  get('world-end').textContent = day(rows.at(-1).d);
  return i => {
    const x = (i+.5)*width;
    cursor.setAttribute('x1',x);
    cursor.setAttribute('x2',x);
    marker.setAttribute('cx',x);
    marker.setAttribute('cy',base-rows[i].gap*scale);
  };
}

function showMode(mode, world, canada, requested) {
  const panel = get('world-panel'), status = get('world-status'), picker = get('world-day');
  const chile = mode === 'chile';
  const bKey = chile ? 'canada':'repo';
  panel.hidden = true;
  get('world-explain').textContent = chile ?
    'Compare Chile’s monetary policy target with Canada’s overnight target. Only dates with observations in both countries count.' :
    'Compare the average cost of central bank funding in Türkiye with the announced one-week repo rate. The cost can change even when the policy rate stays put.';
  try {
    const rows = pairs(mode, world, canada);
    const issues = [];
    for (const key of chile?['chile']:['turkiye','repo']) {
      const source = world[key];
      if (source.status !== 'ok' || Date.now()-Date.parse(source.checkedAt) > 96*3600000) {
        issues.push(labels[key]+' · '+(warnings[source.status]||'Check overdue')+'. '+
          (source.lastSuccessAt?'Using the check from '+stamp(source.lastSuccessAt)+'.':'No verified data yet.'));
      }
    }
    if (!rows.length) issues.push('No comparable days available for this pair.');
    const saved = rows.findIndex(r=>r.d===requested);
    if (requested && saved<0 && rows.length) issues.push('The requested day is outside this sample. Showing the latest comparison.');
    status.classList.toggle('alert',!!issues.length);
    status.textContent = issues.join(' ') || (rows.length+' comparable days · Last '+(chile?'Chilean':'funding')+' check '+stamp(world[mode].checkedAt)+'.');
    if (!rows.length) return;
    const slider=get('world-index'), point=plot(rows);
    slider.max=String(rows.length-1);
    const higher=rows.filter(row=>row.gap>0).length;
    const equal=rows.filter(row=>row.gap===0).length;
    get('world-days').textContent = (chile?'Chile’s target exceeded Canada’s':'Funding cost exceeded the repo rate')+
      ' on '+higher+' of '+rows.length+' comparable days. The rates matched on '+equal+' and the first rate was lower on '+(rows.length-higher-equal)+'. Largest gap selects the latest tie by absolute size.';
    setOptions(picker,rows.map(r=>[r.d,day(r.d)]).reverse());
    const widestIndex=widest(rows);
    function select(i, write=true) {
      const {d,a,b,gap,applied}=rows[i];
      point(i);
      slider.value=String(i);
      const jump=previousChange(rows,i);
      get('world-change').disabled=i===0;
      get('world-change').textContent=jump?'Previous change':'First day';
      get('world-change').onclick=()=>select(jump);
      slider.setAttribute('aria-valuetext', day(d)+' · '+points(gap));
      picker.value=d;
      get('world-a').textContent = labels[mode];
      get('world-b').textContent = labels[bKey];
      get('world-a').href = links[mode];
      get('world-b').href = chile?'https://www.bankofcanada.ca/valet/observations/V39079/json?start_date='+d+'&end_date='+d:links.repo;
      get('world-a-rate').textContent=pct(a);
      get('world-b-rate').textContent=pct(b);
      get('world-a-date').textContent=day(d);
      get('world-b-date').textContent=chile ? day(d) : 'Since '+day(applied);
      get('world-gap').textContent=points(gap);
      get('world-direction').textContent=gap===0?'Rates matched':(chile?'Chile':'Funding')+(gap>0?' higher':' lower');
      get('world-math').textContent='('+pct(a)+' − '+pct(b)+') × 100 = '+points(gap)+' on '+day(d)+'.';
      const link = new URL(location.href);
      link.searchParams.set('rates',mode);
      link.searchParams.set('day',d);
      link.hash='international';
      get('world-share').href='./?rates='+mode+'&day='+d+'#international';
      if (write) history.replaceState(null,'',link);
    }
    picker.onchange=()=>select(rows.findIndex(r=>r.d===picker.value));
    slider.oninput=()=>select(Number(slider.value));
    get('world-latest').onclick=()=>select(rows.length-1);
    get('world-widest').onclick=()=>select(widestIndex);
    get('world-bars').onclick=event=>{
      const box=event.currentTarget.getBoundingClientRect();
      select(Math.max(0,Math.min(rows.length-1,Math.floor((event.clientX-box.left)/box.width*rows.length))));
    };
    select(saved>=0?saved:rows.length-1,false);
    panel.hidden=false;
  } catch {
    status.classList.add('alert');
    status.textContent='Could not verify this rate pair. Try the other comparison or the original sources.';
  }
}

export async function showInternational(canada) {
  const selector = get('world-mode');
  try {
    const res = await fetch('./international.json');
    if (!res.ok) throw Error('Unavailable');
    const world=await res.json();
    if (world.status==='pending') {
      get('world-status').textContent='No international rates collected in this edition.';
      return;
    }
    const params = new URLSearchParams(location.search);
    selector.value = params.get('rates')==='turkiye' || (!params.has('rates') && !world.chile?.observations?.length)?'turkiye':'chile';
    selector.disabled=false;
    get('world-checks').replaceChildren(...Object.keys(links).map(key=>{
      const row = world[key];
      return element('li',labels[key]+' · '+(warnings[row?.status]??'Checked')+' · '+stamp(row?.checkedAt));
    }));
    selector.onchange=()=>showMode(selector.value,world,canada);
    showMode(selector.value,world,canada,params.get('day'));
  } catch {
    get('world-status').textContent='The saved comparisons could not load. Open the sources below.';
  }
}
