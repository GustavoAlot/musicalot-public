export class ReviewDrafts {
  constructor() { this.choices = new Map(); this.open = new Set(); }
  key(task, position) { return `${task}:${position}`; }
  choose(task, position, video) { this.choices.set(this.key(task, position), video); }
  candidate(task, row) {
    const draft = this.choices.get(this.key(task, row.track.position));
    return row.candidates.find(c => c.video_id === draft)?.video_id ?? row.selected_video_id ?? null;
  }
  confirmed(task, position) { this.choices.delete(this.key(task, position)); this.open.delete(this.key(task, position)); }
}

export function confidencePercent(score) {
  return new Intl.NumberFormat('pt-BR', {maximumFractionDigits: 2}).format(score * 100);
}

export function operationType(mode) {
  return {export: 'Só extração', import: 'Importação de arquivo', transfer: 'Transferência completa'}[mode] || 'Operação';
}

export function filterRows(rows, filter) {
  if (filter === 'attention') return rows.filter(row => !row.decision);
  if (filter === 'all') return rows;
  return rows.filter(row => row.status === filter);
}

export function taskProgress(task) {
  const p = task.progress || {};
  const current = p.playlist_id || ['adding', 'uncertain'].includes(p.stage) || p.stage === 'complete' && task.import_id
    ? p.added : p.searched ?? p.extracted ?? 0;
  return {current: current || 0, total: p.total || 0};
}

export function canCreate(task, connected) {
  const report = task.report;
  return Boolean(report && connected && report.pending === 0 && report.searched === report.total
    && report.stage !== 'complete' && !['running', 'queued'].includes(task.status));
}

export function detailSignature(task, config) {
  // Poll timestamps change even when the content shown to the user does not.
  const r = task.report;
  if (!r) return '';
  return JSON.stringify([task.id, task.status, task.message, r.stage, r.searched, r.added, r.pending,
    r.error, r.playlist_id, r.tracks, config.connected, config.account?.name]);
}
