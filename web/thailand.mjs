import { get, element, setOptions } from './series.mjs';

const sources = {policy:'Policy rate', loans:'Loan rates', deposits:'Deposit rates'};
const labels = {term:'12-month deposits', mlr:'Minimum lending rate (MLR)', mrr:'Minimum retail rate (MRR)', mor:'Minimum overdraft rate (MOR)'};
const states = {ok:'Passed', invalid:'Data failed validation', upstream:'Service unavailable', quota:'Request limit reached', missing:'Access not configured', rejected:'Access rejected'};
const pct = n => n.toLocaleString('en-CA',{minimumFractionDigits:2,maximumFractionDigits:6})+'%';
const stamp = s => s.slice(0,16).replace('T',' ')+' UTC';
const day = s => typeof s==='string' && /^\d{4}-\d\d-\d\d$/.test(s) && new Date(s).toISOString().startsWith(s);
const valid = n => Number.isFinite(n) && n>=-5 && n<=50;

export function policyMatch(policy, canada) {
  if (!policy) return null;
  const i = canada.dates.indexOf(policy.date);
  const value = canada.tracks.V39079.data[i];
  return Number.isFinite(value) ? {value, difference:Math.round((policy.rate-value)*10000)/100} : null;
}

export function markets(sample, positiveOnly=false) {
  const days = new Map();
  for (const name of ['loans','deposits']) {
    const series = sample[name]?.data ?? [];
    if (!Array.isArray(series) || series.length>14) throw Error();
    let prior = '';
    for (const row of series) {
      if (!day(row.date) || row.date<=prior) throw Error();
      prior = row.date;
      const entry = days.get(row.date) ?? {};
      for (const key of name==='loans' ? ['mlr','mrr','mor'] : ['term']) {
        if (!Object.hasOwn(row,key)) continue;
        const span = row[key];
        if (!Array.isArray(span) || ![3,4].includes(span.length)) throw Error();
        const [lo,hi,count,positive] = span;
        if (!valid(lo) || !valid(hi) || hi<lo || !Number.isInteger(count) || count<1 || count>2000) throw Error();
        if (span.length===4) {
          if (lo>0) throw Error();
          if (positive===null) {
            if (key!=='term' && hi>0) throw Error();
          } else {
            if (!Array.isArray(positive) || positive.length!==3) throw Error();
            const [a,b,n]=positive;
            if (!valid(a) || !valid(b) || a<=0 || a>b || b>hi || (key!=='term' && b!==hi)
                || !Number.isInteger(n) || n<1 || n>=count) throw Error();
          }
        }
        if (!positiveOnly || lo>0) entry[key] = span.slice(0,3);
        else if (positive) entry[key] = positive;
      }
      days.set(row.date,entry);
    }
  }
  return days;
}

function tile(label,value,caption) {
  const card = element('div');
  card.append(element('span',label), element('strong',value),element('small',caption));
  return card;
}

function policyCards(policy,canada) {
  const board = get('thai-policy');
  board.hidden = !policy;
  if (!policy) return;
  if (!day(policy.date) || !valid(policy.rate)) throw Error();
  const match = policyMatch(policy,canada);
  const gap = match?.difference;
  board.replaceChildren(
    tile('Thailand · policy rate',pct(policy.rate),'Announced '+policy.date),
    tile('Canada · overnight target', match ? pct(match.value) : '—', match ? 'Observed '+policy.date : 'No same-day observation'),
    tile('Thailand minus Canada',match ? (gap>0?'+':'')+gap+' bp' : '—','100 bp = 1 percentage point'));
}

function rangeBar(lo,hi,start,end) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 300 18');
  svg.setAttribute('preserveAspectRatio','none');
  svg.setAttribute('aria-hidden','true');
  function line(left,right,tone,width) {
    const path=document.createElementNS(svg.namespaceURI,'line');
    for (const [k,v] of Object.entries({x1:left,x2:right,y1:9,y2:9,stroke:tone,'stroke-width':width,'stroke-linecap':'round'})) path.setAttribute(k,v);
    svg.append(path);
  }
  const x = value => 6+(value-start)*288/(end-start);
  line(6,294,'#dce2d5',5);
  line(x(lo),x(hi),'currentColor',9);
  return svg;
}

function renderRanges(sample) {
  const days=markets(sample);
  const filtered=markets(sample,true);
  const positive=get('thai-positive');
  const select=get('thai-day');
  const dates=[...days.keys()].sort().reverse();
  get('thai-banks').hidden=!dates.length;
  if (!dates.length) return;
  setOptions(select,dates.map(d=>[d,d]),dates[0]);
  const records=[...days.values()].flatMap(row=>Object.values(row));
  const low=Math.floor(Math.min(0,...records.map(v=>v[0])));
  const high=Math.ceil(Math.max(1,...records.map(v=>v[1])));
  const paint=()=>{
    const table=get('thai-ranges');
    const row=(positive.checked ? filtered : days).get(select.value);
    table.replaceChildren();
    for (const [key,label] of Object.entries(labels)) {
      const line=element('div');
      line.append(element('span',label));
      if (row[key]) {
        const [lo,hi,count]=row[key];
        const range = lo===hi ? pct(lo) : pct(lo)+' – '+pct(hi);
        line.append(rangeBar(lo,hi,low,high),element('b',range),element('small',count+(count===1?' bank':' banks')));
      } else {
        line.append(element('small',days.get(select.value)[key] ? 'No positive range available' : 'No observation'));
      }
      table.append(line);
    }
  };
  select.onchange=paint;
  positive.onchange=paint;
  paint();
}

export async function showThailand(canada) {
  const status=get('thai-status');
  try {
    const response=await fetch('./thailand.json',{cache:'no-cache',credentials:'omit'});
    if(!response.ok) throw Error();
    const doc=await response.json();
    if(doc.status==='pending') {
      status.textContent='No published Thai rate check is available yet.';
      return;
    }
    const {products,sample}=doc;
    const alerts=[];
    if(!Number.isFinite(Date.parse(doc.checkedAt)) || Date.parse(doc.checkedAt)>Date.now()+300000) throw Error();
    if(Date.now()-Date.parse(doc.checkedAt)>96*3600000) alerts.push('The scheduled check is overdue.');
    const checks=[];
    for(const [id,label] of Object.entries(sources)) {
      const state=products[id];
      if(!Object.hasOwn(states,state)) throw Error();
      const at=sample[id]?.checkedAt;
      const result=label+' · '+states[state];
      if(state==='ok' && at!==doc.checkedAt) throw Error();
      if(state!=='ok') alerts.push(result+'. '+(at?'Showing the sample saved '+stamp(at)+'.':'No earlier sample is available.'));
      checks.push(element('li',result+(at?' · Sample saved '+stamp(at):'')));
    }
    get('thai-checks').replaceChildren(...checks);
    policyCards(sample.policy?.data,canada);
    renderRanges(sample);
    status.textContent='Checked '+stamp(doc.checkedAt)+'. '+alerts.join(' ');
    status.classList.toggle('alert',alerts.length>0);
  } catch {
    status.textContent='Could not verify the Thai rate snapshot. See the official bank tables below.';
    status.classList.add('alert');
    get('thai-policy').hidden=get('thai-banks').hidden=true;
  }
}
