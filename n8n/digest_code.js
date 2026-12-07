// Weekly estate digest: reads every workflow on this instance (from the n8n node before this one)
// and lists what to fix before it scales. Same rules as the Python audit's code checks.
const PUBLIC = {
  'n8n-nodes-base.webhook': 'Webhook',
  'n8n-nodes-base.formTrigger': 'Form',
  '@n8n/n8n-nodes-langchain.chatTrigger': 'Chat',
};
const AGENT = ['@n8n/n8n-nodes-langchain.agent', '@n8n/n8n-nodes-langchain.agentTool'];
const AUTH = /^(authorization|token|bearer)$|api[-_ ]?key|apikey|access[-_ ]?token|auth[-_ ]?token|secret|password|private[-_ ]?key/i;
const WRITE = /^(send|create|update|delete|upsert|post|append|reply|publish|insert|executeQuery)/i;
const MSG = /slack|telegram|discord|twilio|gmail|emailSend|whatsapp|teams|smtp/i;

function pairs(o, out = []) {
  if (Array.isArray(o)) o.forEach((v) => pairs(v, out));
  else if (o && typeof o === 'object') {
    if (typeof o.name === 'string' && AUTH.test(o.name) && typeof o.value === 'string') out.push(o.value);
    Object.values(o).forEach((v) => pairs(v, out));
  }
  return out;
}
const isApproval = (n) =>
  (n.parameters || {}).operation === 'sendAndWait' ||
  (n.type === 'n8n-nodes-base.wait' && ['webhook', 'form'].includes((n.parameters || {}).resume)) ||
  n.type === 'n8n-nodes-base.form';
const isWrite = (n) => {
  const p = n.parameters || {};
  if (n.type === 'n8n-nodes-base.httpRequest') return ['POST', 'PUT', 'PATCH', 'DELETE'].includes(String(p.method || 'GET').toUpperCase());
  if (/Trigger$|\.(set|if|code|merge|switch|wait|noOp|filter)$/.test(n.type) || n.type.startsWith('@n8n/')) return false;
  return p.operation ? WRITE.test(p.operation) : MSG.test(n.type);
};

const rows = [];
for (const item of $input.all()) {
  const wf = item.json;
  if (wf.name === $workflow.name) continue; // skip this digest
  const nodes = (wf.nodes || []).filter((n) => n.type !== 'n8n-nodes-base.stickyNote' && !n.disabled);
  const byName = Object.fromEntries(nodes.map((n) => [n.name, n]));
  const findings = [];
  for (const n of nodes) {
    if (PUBLIC[n.type] && (n.parameters || {}).authentication in { undefined: 1, none: 1 }) {
      if (n.type.endsWith('chatTrigger') && !(n.parameters || {}).public) continue;
      findings.push(`${PUBLIC[n.type]} trigger "${n.name}" has no authentication`);
    }
    for (const v of pairs(n.parameters || {})) {
      if (v && !v.startsWith('=') && !v.includes('{{')) findings.push(`Key typed into "${n.name}" instead of a credential`);
    }
  }
  const errorPath = !!(wf.settings || {}).errorWorkflow || nodes.some((n) => n.type === 'n8n-nodes-base.errorTrigger' || n.onError === 'continueErrorOutput');
  if (!errorPath) findings.push('No error workflow or error branch');
  // Write actions reachable from an AI agent without an approval step in between.
  const next = {};
  for (const [src, outs] of Object.entries(wf.connections || {}))
    for (const br of (outs.main || [])) for (const e of br || []) (next[src] = next[src] || []).push(e.node);
  for (const a of nodes.filter((n) => AGENT.includes(n.type))) {
    const seen = new Set();
    const hits = [];
    const q = [[a.name, false]];
    while (q.length) {
      const [cur, gated] = q.shift();
      for (const nx of next[cur] || []) {
        const n = byName[nx];
        if (!n || seen.has(nx + gated)) continue;
        seen.add(nx + gated);
        const g = gated || isApproval(n);
        if (isWrite(n) && !g && !hits.includes(nx)) hits.push(nx);
        q.push([nx, g]);
      }
    }
    if (hits.length)
      findings.push(`AI agent "${a.name}" can trigger ${hits.length} action${hits.length > 1 ? 's' : ''} with no approval step (${hits.slice(0, 2).map((h) => `"${h}"`).join(', ')}${hits.length > 2 ? ', ...' : ''})`);
  }
  const blocking = findings.filter((f) => !f.startsWith('No error'));
  rows.push({
    name: wf.name,
    active: !!wf.active,
    verdict: blocking.length ? 'Fix first' : findings.length ? 'Ready with gaps' : 'Ready to scale',
    findings: [...new Set(findings)],
  });
}
const order = { 'Fix first': 0, 'Ready with gaps': 1, 'Ready to scale': 2 };
rows.sort((a, b) => order[a.verdict] - order[b.verdict] || a.name.localeCompare(b.name));
const count = (v) => rows.filter((r) => r.verdict === v).length;
const lines = [
  `*Workflow estate, week of ${$now.toFormat('LLL d')}*`,
  `${rows.length} workflows (${rows.filter((r) => r.active).length} active): ${count('Fix first')} fix first, ${count('Ready with gaps')} ready with gaps, ${count('Ready to scale')} ready to scale.`,
  '',
  ...rows.filter((r) => r.verdict !== 'Ready to scale').map((r) => `• ${r.verdict}: ${r.name}${r.active ? ' (active)' : ''}\n    ${r.findings.join('; ')}`),
];
return [{ json: { digest: lines.join('\n'), counts: { fix_first: count('Fix first'), gaps: count('Ready with gaps'), ready: count('Ready to scale') }, workflows: rows } }];
