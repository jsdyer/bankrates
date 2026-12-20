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
test('positive filter counts complete bank reports and never invents a subset',()=>{
  const date='2026-06-02';
  const row={date,mlr:[0,8,4,[6,8,3]],mor:[0,0,4,null],mrr:[0,9,4]};
  const sample={loans:{data:[row]},deposits:{data:[{date,term:[0,7,4,[1,4,2]]}]}};
  assert.deepEqual(markets(sample,true).get(date),{mlr:[6,8,3],term:[1,4,2]});
  assert.deepEqual(markets(sample).get(date),{mlr:[0,8,4],mor:[0,0,4],mrr:[0,9,4],term:[0,7,4]});
  for(const bad of [[0,8,1],[6,8,4],[6,7,1],[6,9,3],null]){
    row.mlr[3]=bad;
    assert.throws(()=>markets(sample,true));
  }
});
