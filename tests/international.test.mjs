import test from 'node:test';
import assert from 'node:assert/strict';
import { pairs, widest, previousChange } from '../web/international.mjs';

const checkedAt='2026-12-23T12:00:00Z';
const source=observations=>({checkedAt,lastSuccessAt:checkedAt,status:'ok',observations});
const days=['2026-12-19','2026-12-20','2026-12-21','2026-12-22'];
const canada={dates:days,tracks:{V39079:{data:[2,null,3,3]}}};

test('matched Chilean and Canadian targets require exact observation dates, including zero',()=>{
  const chile=source([[days[0],0],[days[1],2],[days[3],5]]);
  const rows=pairs('chile',{chile},canada);
  assert.deepEqual(rows.map(r=>r.gap),[-200,200]);
  assert.equal(rows[1].d,days[3]);
  assert.equal(widest(rows),1);
});
test('funding uses the dated policy setting and stops at the last valid policy check',()=>{
  const turkiye=source(days.map(d=>[d,39]));
  const repo=source([[days[1],36],[days[2],37]]);
  const rows=pairs('turkiye',{turkiye,repo});
  assert.deepEqual(rows.map(r=>r.gap),[300,200,200]);
  assert.equal(rows[2].applied,days[2]);
  assert.equal(widest(rows),0);
  assert.equal(previousChange(rows,2),1);
  assert.equal(previousChange(rows,1),0);
  assert.equal(previousChange(rows,0),0);
  repo.status='upstream';
  repo.lastSuccessAt='2026-12-20T22:00:00Z'; // 21 December in Türkiye
  assert.equal(pairs('turkiye',{turkiye,repo}).at(-1).d,days[2]);
});
test('malformed, unordered or duplicate observations and invalid dates are rejected',()=>{
  for(const observations of [[[days[1],null]],[[days[1],2],[days[1],3]],
    [[days[3],2],[days[0],3]],[['2026-02-31',3]],[[days[2],Infinity]]]){
    assert.throws(()=>pairs('chile',{chile:source(observations)},canada));
  }
});
