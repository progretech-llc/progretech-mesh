import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const source=readFileSync(new URL('../static/js/app.js',import.meta.url),'utf8');
function declaration(name,async=false){const start=source.indexOf(`  ${async?'async ':''}function ${name}(`);assert.notEqual(start,-1);return source.slice(start,source.indexOf('\n  }',start)+4);}
function terminal(top){
 const list={children:[],clientHeight:100,scrollHeight:500,scrollTop:top,_html:'',querySelector(){return null;},appendChild(item){this.children.push(item);this.scrollHeight+=20;},get firstElementChild(){return this.children[0];},get lastElementChild(){return this.children.at(-1);},set innerHTML(value){this._html=value;this.children=[];this.scrollHeight=0;},get innerHTML(){return this._html;}};
 const context={eventList:list,liveEvents:[],selectedAgentId:'agent',eventMatchesFilters:()=>true,terminalDirection:()=>({cls:'dir-in',label:'IN'}),severityFor:()=> 'info',escapeHtml:String,safeDetailPayload:()=>({}),speakAgentReply(){},FactoryFiles:{links(){}},document:{createElement(){return {innerHTML:'',className:'',appendChild(){},scrollIntoView(){throw Error('A terminal update moved the outer page');}};}}};
 vm.createContext(context);vm.runInContext([declaration('terminalAtBottom'),declaration('appendLiveEvent'),declaration('rerenderFilteredEvents')].join('\n'),context);
 return {list,context,append:()=>vm.runInContext('appendLiveEvent({type:"event",message:"new"})',context),poll:()=>vm.runInContext('rerenderFilteredEvents()',context)};
}
test('live updates follow the bottom inside the terminal without scrolling the page',()=>{const t=terminal(400);t.append();assert.equal(t.list.scrollTop,520);});
test('live updates preserve a reader looking at older terminal entries',()=>{const t=terminal(140);t.append();assert.equal(t.list.scrollTop,140);});
test('periodic history replacement preserves the terminal reading position',()=>{const t=terminal(140);t.context.liveEvents=Array.from({length:30},()=>({type:'event',message:'history'}));t.poll();assert.equal(t.list.scrollTop,140);assert.equal(t.list.children.length,30);});
test('periodic history replacement still follows when already at the bottom',()=>{const t=terminal(400);t.context.liveEvents=Array.from({length:30},()=>({type:'event',message:'history'}));t.poll();assert.equal(t.list.scrollTop,600);});
test('relay copy announces full instructions and how to retrieve the URL and key',async()=>{
 let copied,notice,duration;
 const context={fetch:async()=>({ok:true,json:async()=>({base_url:'https://mesh.example/v1',api_key:'fixture-key',models:['reviewer'],recommended_model:'reviewer',expires_at:2000000000})}),copyTextCompatible:async text=>{copied=text;return true;},showToast:(text,ms)=>{notice=text;duration=ms;},window:{prompt(){throw Error('Unexpected fallback');}},Date,encodeURIComponent};
 vm.createContext(context);vm.runInContext(declaration('copyIdeRelaySetup',true),context);await vm.runInContext('copyIdeRelaySetup()',context);
 assert.match(copied,/Base URL: https:\/\/mesh.example\/v1/);assert.match(copied,/API key: fixture-key/);assert.match(notice,/setup instructions copied to your clipboard/);assert.match(notice,/Paste them into Notepad or another text editor/);assert.match(notice,/URL and API key/);assert.equal(duration,10000);
});
