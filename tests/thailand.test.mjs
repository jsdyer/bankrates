import test from 'node:test';
import assert from 'node:assert/strict';
import {markets,policyMatch} from '../web/thailand.mjs';
test('policy differences only on a shared observation date',()=>{
  const canada={dates:['2026-06-01','2026-06-02'],tracks:{V39079:{data:[2.25,null]}}};
  assert.deepEqual(policyMatch({date:'2026-06-01',rate:1},canada),{value:2.25,difference:-125});
  for(const date of ['2026-06-02','2026-06-03']) assert.equal(policyMatch({date,rate:2},canada),null);
});
test('independent dates never reuse a rate from another day',()=>{
  const data={loans:{data:[{date:'2026-06-01',mlr:[1,2,4]}]},deposits:{data:[{date:'2026-06-02',term:[0,2,5]}]}};
  const days=markets(data);
  assert.equal(days.size,2);
  assert.deepEqual(days.get('2026-06-02'),{term:[0,2,5]});
  for(const pair of [[1,0,4],[1,null,3],[0,1,0],[0,1.1,Infinity]]){
    data.deposits.data[0].term=pair;
    assert.throws(()=>markets(data));
  }
});
