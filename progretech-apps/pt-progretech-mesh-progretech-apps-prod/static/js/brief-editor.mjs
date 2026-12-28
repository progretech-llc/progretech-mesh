import {fields, emptyBrief, exampleBrief, encode, readBrief, inspect} from './brief-model.mjs';

const byId=id=>document.getElementById(id);
let dirty=false;
let revision=0;

function current() {
  const brief=emptyBrief();
  for (const field of fields) brief[field]=byId(field).value;
  return brief;
}

function render() {
  let card;
  const brief=current();
  try {
    encode(brief);
    card=inspect(brief);
    byId('save').disabled=!fields.some(key=>brief[key].trim());
  } catch (error) {
    byId('save').disabled=true;
    card={title:'',description:'',checks:0,missing:[error.message]};
  }
  byId('card-title').textContent=card.title || 'Your task title';
  byId('description').textContent=card.description || 'Your brief and numbered checks will appear here.';
  byId('length').textContent=card.description.length.toLocaleString('en-US')+' / 4,000 characters';
  byId('count').textContent=card.checks+(card.checks===1?' check':' checks');
  byId('issues').replaceChildren(...card.missing.map(message=>{
    const item=document.createElement('li');
    item.textContent=message;
    return item;
  }));
  const ready=!card.missing.length;
  byId('readiness').textContent=ready?'Ready for manual review in Factory.':'Before importing into Factory';
  byId('readiness').classList.toggle('ready',ready);
}

function setDraft(brief,label) {
  revision++;
  for (const key of fields) byId(key).value=brief[key];
  byId('title').setSelectionRange(0,0);
  dirty=false;
  byId('mode').textContent=label;
  byId('file-status').textContent='';
  byId('status').textContent='';
  render();
}

function allowReplace() {
  return !dirty || confirm('Replace your current edits? Download a copy first if you need to keep them.');
}

byId('editor').addEventListener('input',()=>{
  revision++;
  dirty=true;
  byId('mode').textContent='Draft only';
  byId('file-status').textContent='';
  byId('status').textContent='';
  render();
});
byId('try').onclick=()=>{
  if (!allowReplace()) return;
  setDraft(exampleBrief(),'Example');
  byId('status').textContent='Fictional task loaded. Edit the text or start blank.';
  byId('title').focus();
};
byId('reset').onclick=()=>{
  if (!allowReplace()) return;
  setDraft(emptyBrief(),'Draft only');
  byId('title').focus();
};
byId('save').onclick=()=>{
  const blob=new Blob([encode(current())],{type:'application/json'});
  const link=document.createElement('a');
  link.href=URL.createObjectURL(blob);
  link.download='mesh-brief.json';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  dirty=false;
  byId('file-status').textContent='Download requested. Check your saved file before closing.';
};
byId('restore').onclick=()=>byId('file').click();
byId('file').onchange=async event=>{
  const file=event.target.files[0], stamp=revision;
  event.target.value='';
  if (!file) return;
  try {
    const brief=await readBrief(file);
    if (stamp!==revision) throw Error('Your draft changed while the file opened. Choose the file again.');
    if (!allowReplace()) return;
    setDraft(brief,'Local file');
    byId('file-status').textContent='Draft opened here. No information was sent.';
    byId('title').focus();
  } catch (error) {
    byId('file-status').textContent=error.message;
  }
};

function network() {
  byId('network').textContent=navigator.onLine?'Local editing':'Working offline';
  byId('connect').hidden=!navigator.onLine;
}
window.addEventListener('offline',network);
window.addEventListener('online',network);
window.addEventListener('beforeunload',event=>{
  if (dirty) {event.preventDefault();event.returnValue='';}
});
// Keep browser history and the back/forward cache free of the last draft.
window.addEventListener('pagehide',()=>setDraft(emptyBrief(),'Draft only'));
window.addEventListener('pageshow',event=>{
  if (event.persisted) {
    setDraft(emptyBrief(),'Draft only');
    network();
  }
});
setDraft(emptyBrief(),'Draft only');
network();
