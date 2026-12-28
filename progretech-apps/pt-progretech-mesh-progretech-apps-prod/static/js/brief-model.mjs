// A brief contains only editable text. Routing belongs to the signed Factory form.
const format = 'progretech.mesh.brief/1';
export const fields = ['title', 'goal', 'scope', 'checks'];
const limit = 32 * 1024;
const forbidden = /[\u0000-\u0009\u000b-\u001f\u007f\u202a-\u202e\u2066-\u2069\ud800-\udfff]/u;

export function emptyBrief() {
  return {format, title:'', goal:'', scope:'', checks:''};
}

export function exampleBrief() {
  return {
    format, title:'Reconcile the bin count',
    goal:'Identify mismatches between the bin count and the inventory sheet. Give the shift lead a short review list.',
    scope:'Use a copy of the sample sheet. Flag differences for review. Leave the ledger unchanged.',
    checks:'Show the bin and quantity difference for each mismatch.\nReconcile the totals to the sample sheet.\nList unresolved counts separately.'
  };
}

function checkShape(value) {
  if (!value || value.format!==format || Object.keys(value).length!==fields.length+1 ||
      fields.some(key=>!Object.hasOwn(value,key) || typeof value[key]!=='string')) {
    throw Error('Choose a Mesh brief JSON file. Your current work is unchanged.');
  }
  for (const key of fields) {
    const text=value[key];
    if (text.length>(key==='title'?160:4000) || forbidden.test(text) ||
        (key==='title' && text.includes('\n'))) {
      throw Error('Use a single-line title of up to 160 characters and plain text in the other fields.');
    }
  }
  return value;
}

export function encode(value) {
  const text=JSON.stringify(checkShape(value), null, 2)+'\n';
  if (new TextEncoder().encode(text).length>limit) throw Error('Shorten the brief to fit the 32 KiB draft limit.');
  return text;
}

export async function readBrief(file) {
  if (!file || !file.size || file.size>limit) throw Error('Choose a nonempty Mesh brief file up to 32 KiB.');
  let parsed;
  try {
    const raw=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    parsed=JSON.parse(raw);
  } catch {
    throw Error('The file could not be read as UTF-8 JSON. Your work is unchanged.');
  }
  return checkShape(parsed);
}

export function inspect(brief) {
  checkShape(brief);
  const title=brief.title.trim();
  const goal=brief.goal.trim();
  const scope=brief.scope.trim();
  const checks=brief.checks.split('\n').map(text=>text.trim()).filter(Boolean);
  const description=[
    goal,
    scope && 'Scope and limits\n'+scope,
    checks.length && 'Acceptance criteria\n'+checks.map((s,i)=>(i+1)+'. '+s).join('\n')
  ].filter(Boolean).join('\n\n');
  const missing=[];
  if (!title) missing.push('Add a title.');
  if (!goal) missing.push('Describe the result you need.');
  if (!checks.length) missing.push('Add a check for the result.');
  if (checks.length>new Set(checks.map(text=>text.toLowerCase())).size)
    missing.push('Remove repeated checks.');
  if ((title+description).includes('@'))
    missing.push('Remove @ mentions. Choose your assignee in the connected Factory.');
  if (description.length>4000) missing.push('Shorten the brief to 4,000 characters including headings and numbering.');
  // The native Office also caps its serialized envelope, counting escaped Unicode.
  const escaped=JSON.stringify([title,description]).replace(/[^\x20-\x7e]/g,'......').length;
  if (escaped>15800) missing.push('Shorten the text to fit the Factory message size limit.');
  return {title,description,missing,checks:checks.length};
}
