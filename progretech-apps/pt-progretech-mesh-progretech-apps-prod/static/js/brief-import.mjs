import {readBrief, inspect} from './brief-model.mjs';

// The signed board already owns routing, authorization, attachment upload and task creation.
// A local file only supplies a proposed title and description after a separate review.
const el=id=>document.getElementById(id);
const form=el('missionForm');
const host=el('officeHost');
const details=el('brief-import');
const feedback=el('brief-message');
const review=el('brief-review');
let preview=null, sequence=0, reading=false, importedHost='';

function clear() {
  sequence++;
  preview=null;
  reading=false;
  review.hidden=true;
  el('brief-source').value='';
  el('brief-payload').textContent='';
  feedback.textContent='';
}
function boardReady() {
  return el('missionDialog').open && host.value && !el('openMission').disabled;
}
function pristine() {
  return !form.elements.title.value && !form.elements.description.value &&
    !form.elements.assignee.value && !form.elements.dependsOn.selectedOptions.length &&
    !el('missionFormFiles').files.length;
}
function dismiss() {
  clear();
  details.open=false;
}
function forgetImport() {
  importedHost='';
  el('brief-bound').hidden=true;
  el('brief-board').textContent='';
}
function removeText() {
  form.elements.title.value='';
  form.elements.description.value='';
  forgetImport();
}
form.addEventListener('reset',()=>{forgetImport();dismiss();});
el('brief-remove').onclick=()=>{
  if (confirm('Clear the imported title and brief, including your edits?')) removeText();
};
window.addEventListener('pagehide',()=>{
  if (importedHost) removeText();
  dismiss();
});
// Refresh can replace the selected gateway without a change event.
form.addEventListener('submit',event=>{
  const changed=importedHost && (!boardReady() || host.value!==importedHost);
  if (!preview && !reading && !changed) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  if (changed) {
    el('brief-notice').textContent='Board unavailable or changed. Return to the original board or clear the imported text.';
    el('brief-remove').focus();
  } else {
    details.open=true;
    feedback.textContent='Use or discard the pending preview before creating a task.';
  }
},true);
el('missionDialog').addEventListener('close',dismiss);
host.addEventListener('change',dismiss);
el('brief-cancel').onclick=clear;

el('brief-source').onchange=async event=>{
  const file=event.target.files[0];
  clear();
  if (!file) return;
  const selected=host.value, expected=sequence;
  reading=true;
  try {
    const card=inspect(await readBrief(file));
    if (sequence!==expected) return;
    if (!boardReady() || host.value!==selected) throw Error('Reconnect and reopen the draft on the intended board.');
    if (card.missing.length) throw Error('Edit the local draft before importing. '+card.missing.join(' '));
    preview={card,selected};
    el('brief-payload').textContent=card.title+'\n\n'+card.description;
    review.hidden=false;
    feedback.textContent='Review the complete text for '+host.selectedOptions[0].text+'. No card has been sent.';
  } catch (error) {
    if (sequence===expected) feedback.textContent=error.message;
  } finally {
    if (expected===sequence) reading=false;
  }
};
el('brief-apply').onclick=()=>{
  if (!preview || !boardReady() || host.value!==preview.selected) {
    clear();
    feedback.textContent='The board changed. Reconnect and open the file again.';
    return;
  }
  if (!pristine()) {
    feedback.textContent='Your existing work is unchanged. Clear the title, description, assignee, dependencies and attachments before using a draft.';
    return;
  }
  const {title,description}=preview.card;
  dismiss();
  form.elements.title.value=title;
  form.elements.description.value=description;
  form.elements.needsApproval.checked=true;
  importedHost=host.value;
  el('brief-board').textContent='Reviewed for '+host.selectedOptions[0].text+'.';
  el('brief-notice').textContent='Check the assignee and dependencies before creating the task.';
  el('brief-bound').hidden=false;
  form.elements.title.focus();
};
