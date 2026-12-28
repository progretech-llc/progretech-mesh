import test from 'node:test';
import assert from 'node:assert/strict';
import {emptyBrief,exampleBrief,readBrief,encode,inspect} from '../static/js/brief-model.mjs';

const file=content=>new Blob([content],{type:'application/json'});
const valid=exampleBrief();

test('a saved partial brief reopens without becoming a valid task',async()=>{
  const draft={...emptyBrief(),goal:'Keep the order intact'};
  assert.deepEqual(await readBrief(file(encode(draft))),draft);
  assert.equal(inspect(draft).missing.length,2);
});
test('the editable example compiles to the native Intake title and description',async()=>{
  const draft=await readBrief(file(encode(valid)));
  const result=inspect(draft);
  assert.equal(result.title,valid.title);
  assert.match(result.description,/Scope and limits\nUse a copy/);
  assert.match(result.description,/3\. List unresolved counts/);
  assert.equal(result.checks,3);
  assert.deepEqual(result.missing,[]);
  assert.deepEqual(Object.keys(draft),['format','title','goal','scope','checks']);
});
test('plain user text is preserved while whitespace-only checks are removed',()=>{
  const draft={...valid,title:'  Résumé • 状態  ',checks:' A < B \n\n☀\n',scope:''};
  const result=inspect(draft);
  assert.equal(result.title,'Résumé • 状態');
  assert.equal(result.checks,2);
  assert.match(result.description,/1\. A < B\n2\. ☀$/);
  assert.doesNotMatch(result.description,/Scope/);
});
test('routing, controls, permissions and extra metadata cannot be imported',async()=>{
  for (const field of ['approvals','gateway','assignee','agent','token','autoQueue','needsApproval','files','dependsOn','__proto__']) {
    const value={...valid,[field]:false};
    await assert.rejects(readBrief(file(JSON.stringify(value))));
  }
  for (const value of [null,{},[],{...valid,format:'different'},{...valid,checks:['array']},{...valid,goal:'\0bad'},
    {...valid,title:'two\nlines'},{...valid,title:'\u202e'},{...valid,title:'a'.repeat(161)}]) {
    await assert.rejects(readBrief(file(JSON.stringify(value))));
  }
});
test('oversize and malformed backups never pass parsing',async()=>{
  for (const input of ['', 'xx', new Uint8Array([255]),' '.repeat(32769)]) {
    await assert.rejects(readBrief(file(input)));
  }
});
test('role mentions, repeated checks and over-length descriptions block Intake',()=>{
  for (const field of ['title','goal','scope','checks']) {
    assert.match(inspect({...valid,[field]:'@operator'}).missing.join(' '),/@/);
  }
  assert.match(inspect({...valid,checks:' verify \nVERIFY'}).missing.join(' '),/repeated/);
  assert.match(inspect({...valid,checks:'t'.repeat(4000)}).missing.join(' '),/4,000/);
  assert.match(inspect({...valid,goal:'月'.repeat(3200)}).missing.join(' '),/size/);
  assert.equal(inspect({...valid,title:'A'.repeat(160)}).missing.length,0);
});
