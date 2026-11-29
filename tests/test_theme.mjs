import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const script = readFileSync(new URL('../static/js/theme.js', import.meta.url), 'utf8');
function run({saved=null,light=false,denied=false}={}) {
  const events={},mediaEvents={},buttonEvents={},attributes={},stored=[];
  const root={dataset:{},style:{}};
  const button={classList:{add(){}},setAttribute(k,v){attributes[k]=v;},addEventListener(k,fn){buttonEvents[k]=fn;}};
  const media={matches:light,addEventListener(k,fn){mediaEvents[k]=fn;}};
  const doc={documentElement:root,readyState:'complete',querySelector(selector){return selector==='.top-actions'?{appendChild(){}}:null;},createElement(){return button;}};
  const win={matchMedia(){return media;},localStorage:{getItem(){if(denied)throw Error('Storage denied');return saved;},setItem(k,v){if(denied)throw Error('Storage denied');stored.push([k,v]);}},addEventListener(k,fn){events[k]=fn;}};
  vm.runInNewContext(script,{document:doc,window:win});
  return {root,attributes,button,stored,click:()=>buttonEvents.click(),storage:e=>events.storage(e),system(value){media.matches=value;mediaEvents.change();}};
}
test('saved light theme overrides system and toggles to durable dark preference',()=>{
  const page=run({saved:'light',light:false});
  assert.equal(page.root.dataset.theme,'light');
  assert.equal(page.root.style.colorScheme,'light');
  assert.equal(page.attributes['aria-label'],'Switch to dark mode');
  page.click();
  assert.equal(page.root.dataset.theme,'dark');
  assert.equal(page.attributes['aria-pressed'],'false');
  assert.deepEqual(page.stored,[['mesh-theme','dark']]);
  page.system(true);
  assert.equal(page.root.dataset.theme,'dark');
});
test('system preference tracks the OS until user selects an explicit theme',()=>{
  const page=run({saved:'invalid',light:false});
  assert.equal(page.root.dataset.theme,'dark');
  page.system(true);
  assert.equal(page.root.dataset.theme,'light');
  page.click();
  page.system(true);
  assert.equal(page.root.dataset.theme,'dark');
});
test('blocked storage does not prevent page rendering or theme toggles',()=>{
  const page=run({denied:true,light:true});
  assert.equal(page.root.dataset.theme,'light');
  page.click();
  assert.equal(page.root.dataset.theme,'dark');
});
test('cross-tab changes and cleared preferences apply without a reload',()=>{
  const page=run({saved:'dark',light:true});
  page.storage({key:'unrelated',newValue:'light'});
  assert.equal(page.root.dataset.theme,'dark');
  page.storage({key:'mesh-theme',newValue:'light'});
  assert.equal(page.root.dataset.theme,'light');
  page.storage({key:'mesh-theme',newValue:null});
  page.system(false);
  assert.equal(page.root.dataset.theme,'dark');
});
