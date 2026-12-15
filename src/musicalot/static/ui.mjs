import {ReviewDrafts, confidencePercent, operationType, filterRows, taskProgress, canCreate, detailSignature} from './view-model.mjs?v=4';

const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const stage = value => ({queued:'Na fila',running:'Em andamento',complete:'Concluída',review:'Pronta para revisar',failed:'Requer atenção',paused:'Pausada',searching:'Buscando no YouTube Music',extracting:'Lendo playlist do Spotify',starting:'Conectando ao Spotify',adding:'Adicionando músicas',creating:'Criando playlist',uncertain:'Conferindo adição anterior'}[value] || 'Preparando');
const duration = seconds => seconds ? `${Math.floor(seconds / 60)}:${String(Math.round(seconds % 60)).padStart(2,'0')}` : 'Duração não informada';

export function createApplication(document, options = {}) {
  const win = document.defaultView;
  const $ = id => document.getElementById(id);
  const drafts = new ReviewDrafts();
  const nodes = new Map();
  const state = {config: null, tasks: [], selected: options.selected ?? win.sessionStorage.getItem('musicalot.selectedTask'),
    task: null, signature: '', filter: 'attention', page: 0, polling: false, pointerUntil: 0, resetList: true};
  let authSignature = '', popup = null, timer = null, confirming = null, refreshFlight = null;

  function notice(message) { $('notice-text').textContent = message; $('notice').hidden = !message; }
  async function api(path, init = {}) {
    if (options.request) return options.request(path, init);
    const headers = {'X-Musicalot-Token': state.config?.csrf, ...init.headers};
    const body = init.body;
    if (body && !(body instanceof win.FormData)) {
      headers['Content-Type'] = 'application/json';
      init = {...init, body: JSON.stringify(body)};
    }
    const response = await win.fetch('/api' + path, {...init, headers});
    const value = await response.json();
    if (!response.ok) throw Error(typeof value.detail === 'string' ? value.detail : 'Confira os campos e tente novamente.');
    return value;
  }
  async function safe(action) {
    try { await action(); } catch (error) { notice(error.message || 'Não foi possível concluir. Tente novamente.'); }
  }
  function modal(id) { $(id).showModal(); }
  function downloads(task) {
    const links = task.intermediate ? ['csv','json'].map(k => `<a class="download" href="/api/tasks/${task.id}/download/${k}">↓ ${k.toUpperCase()}</a>`).join('') : '';
    return links + (task.import_id ? `<a class="download" href="/api/tasks/${task.id}/download/report">↓ Relatório</a>` : '');
  }

  function renderTasks() {
    const present = new Set(state.tasks.map(task => task.id));
    for (const [id,node] of nodes) if (!present.has(id)) {
      if (node.contains($('detail'))) $('tasks').appendChild($('detail'));
      node.remove(); nodes.delete(id);
    }
    $('tasks-empty').hidden = state.tasks.length > 0;
    for (const [index, task] of state.tasks.entries()) {
      let node = nodes.get(task.id);
      if (!node) {
        node = document.createElement('article'); node.className = 'task'; node.dataset.id = task.id;
        node.innerHTML = '<div class="task-heading"><span class="operation-tag"></span><h3 class="task-name"></h3><p class="task-caption"></p></div><span class="badge"></span><progress aria-label="Progresso da playlist"></progress><p class="task-message" hidden></p><div class="task-actions"></div><div class="task-detail-host"></div>';
        node.querySelector('.task-detail-host').id = 'task-detail-' + task.id;
        nodes.set(task.id, node);
      }
      const existing = $('tasks').querySelectorAll('.task')[index];
      if (existing !== node) $('tasks').insertBefore(node, existing || null);
      node.classList.toggle('selected', state.selected === task.id);
      const type = node.querySelector('.operation-tag');
      type.textContent = operationType(task.mode); type.dataset.operation = task.mode;
      type.setAttribute('aria-label', 'Tipo de operação: ' + operationType(task.mode));
      const p = task.progress || {}, progress = taskProgress(task);
      node.querySelector('.task-name').textContent = p.name || task.intermediate?.name || (task.mode === 'export' ? 'Exportando sua playlist' : 'Preparando sua transferência');
      node.querySelector('.task-caption').textContent = `${stage(p.stage)} · ${progress.current}${progress.total ? ' de ' + progress.total : ''} músicas`;
      const badge = node.querySelector('.badge'); badge.textContent = stage(task.status); badge.className = 'badge ' + task.status;
      const bar = node.querySelector('progress'); bar.max = progress.total || 1;
      if (progress.total) bar.value = progress.current; else bar.removeAttribute('value');
      const message = node.querySelector('.task-message'); message.textContent = task.message || p.error || ''; message.hidden = !message.textContent;
      const running = ['running','queued'].includes(task.status);
      const expanded = state.selected === task.id;
      const actions = downloads(task) + (task.import_id ? `<button type="button" data-task="${task.id}" aria-expanded="${expanded}" aria-controls="task-detail-${task.id}">${expanded ? 'Ocultar músicas e pendências ↑' : 'Ver músicas e pendências ↓'}</button>` : '')
        + (running ? `<button type="button" data-action="pause" data-id="${task.id}">Pausar</button>` : ['failed','paused'].includes(task.status) && !p.playlist_id && p.stage !== 'creating' ? `<button type="button" data-action="resume" data-id="${task.id}">Retomar buscas</button>` : '');
      const actionsNode = node.querySelector('.task-actions');
      // Keep the existing buttons while polling. Replacing them can discard a click in progress.
      if (actionsNode.dataset.signature !== actions) { actionsNode.innerHTML = actions; actionsNode.dataset.signature = actions; }
      if (expanded) {
        const host = node.querySelector('.task-detail-host');
        if ($('detail').parentElement !== host) host.appendChild($('detail'));
      }
    }
  }

  function renderAuth() {
    const c = state.config, account = c.account;
    const publicMode = c.mode === 'public';
    $('open-settings').hidden = publicMode;
    $('public-welcome').hidden = !publicMode || c.logged_in;
    document.querySelector('.workspace').hidden = publicMode && !c.logged_in;
    document.querySelector('.activity').hidden = publicMode && !c.logged_in;
    $('public-policy').hidden = !publicMode;
    $('delete-account').hidden = !publicMode || !c.logged_in;
    $('disconnect').textContent = publicMode ? 'Sair' : 'Desconectar';
    if (publicMode) {
      $('deployment-badge').textContent = 'Beta público gratuito';
      $('footer-copy').textContent = 'Gratuito. Seu histórico é privado e pode ser excluído.';
    }
    $('connection-badge').textContent = c.connected ? 'Conta conectada' : c.auth.stage === 'waiting' ? 'Aguardando Google' : 'Não conectado';
    $('connection-badge').classList.toggle('connected', c.connected);
    $('auth-status').textContent = c.connected ? `${account?.name || 'Sua conta'}${account?.handle ? ' · ' + account.handle : ''}. Pronta para criar sua playlist.`
      : c.tokens_saved ? 'O acesso foi autorizado. Verifique a conexão com YouTube Music para continuar.'
      : c.oauth_configured ? 'Escolha sua conta na página do Google e permita o acesso às playlists.'
      : 'O login Google ainda precisa ser ativado por quem configura o Musicalot. Você já pode buscar as músicas.';
    $('connect').textContent = c.connected ? 'Trocar conta Google' : 'Continuar com Google';
    $('connect').disabled = ['waiting','verifying'].includes(c.auth.stage);
    $('check-connection').hidden = !c.tokens_saved;
    $('disconnect').hidden = publicMode ? !c.logged_in : !c.tokens_saved;
    $('cancel-auth').hidden = !['waiting','verifying'].includes(c.auth.stage);
    const signature = JSON.stringify(c.auth);
    if (signature !== authSignature) {
      authSignature = signature;
      $('auth-code').hidden = c.auth.stage !== 'waiting';
      if (c.auth.stage === 'waiting') $('auth-code').innerHTML = `<a href="${escape(c.auth.url)}" target="_blank" rel="noreferrer">Continuar na página do Google ↗</a>${c.auth.user_code ? `<p>Informe este código:</p><strong>${escape(c.auth.user_code)}</strong>` : '<p>Escolha a conta na aba do Google. Esta página atualiza quando você terminar.</p>'}`;
      if (['failed','verification_failed'].includes(c.auth.stage)) notice(c.auth.message);
    }
    $('callback-url').textContent = win.location.origin + '/api/auth/callback';
  }

  function rowMarkup(row, task, locked) {
    const t = row.track, chosen = drafts.candidate(task.id, row);
    const searching = ['running','queued'].includes(task.status);
    const approved = row.candidates.find(c => c.video_id === row.selected_video_id);
    const best = approved || row.candidates[0];
    const label = row.decision === 'skip' ? 'Pulada' : row.decision === 'manual' ? 'Revisada' : ({found:'Encontrada',doubtful:'Revisar versão',not_found:'Não encontrada',error:'Busca falhou'}[row.status]);
    const open = drafts.open.has(drafts.key(task.id, t.position));
    let summary = best ? `${approved ? 'Versão escolhida' : 'Melhor candidato'}: <strong>${escape(best.title)}</strong> — ${escape(best.artists.join(', '))} <span class="subtle">· ${confidencePercent(best.confidence)}% de confiança</span>`
      : row.status === 'error' ? 'A busca não terminou. Use Retomar buscas para tentar novamente.' : 'Não encontramos uma versão suficientemente próxima. Você pode pular esta música.';
    if (row.decision === 'skip') summary = 'Você escolheu deixar esta música fora da playlist de destino.';
    return `<article class="track-row" data-position="${t.position}"><span class="position">${t.position}</span><div><div class="track-heading"><div><h3 class="track-name">${escape(t.title)}</h3><p class="artist">${escape(t.artists.join(', '))} · ${escape(t.album || 'Álbum não informado')}</p></div><span class="track-status ${row.status}">${label}</span></div><p class="match-summary">${summary}</p>${!locked ? `${row.candidates.length ? `<details class="candidate-picker" data-position="${t.position}" ${open ? 'open' : ''}><summary>${row.decision === 'automatic' || row.decision === 'manual' ? 'Ver opções / trocar versão' : 'Escolher uma versão'} →</summary><div class="candidate-list">${row.candidates.map(c => `<div class="candidate"><label><input type="radio" name="candidate-${t.position}" data-choice="${t.position}" value="${escape(c.video_id)}" ${chosen === c.video_id ? 'checked' : ''}><span class="candidate-text"><strong>${escape(c.title)}</strong><small>${escape(c.artists.join(', '))}<br>${escape(c.album || 'Álbum não informado')} · ${duration(c.duration_seconds)} · ${confidencePercent(c.confidence)}% de confiança${c.official ? ' · Faixa de catálogo' : ''}</small></span></label><a class="listen" href="https://music.youtube.com/watch?v=${encodeURIComponent(c.video_id)}" target="_blank" rel="noreferrer">Ouvir ↗</a></div>`).join('')}</div><p class="candidate-note">${searching ? 'A busca continua. Aguarde o fim para confirmar. ' : ''}Selecionar uma opção não confirma a troca. Clique em Usar esta versão quando decidir.</p><div class="review-actions"><button type="button" class="approve-button" data-approve="${t.position}" ${chosen && !searching ? '' : 'disabled'}>Usar esta versão</button><button type="button" class="text-button" data-skip="${t.position}" ${searching ? 'disabled' : ''}>Pular música</button></div></details>` : `<button type="button" class="text-button" data-skip="${t.position}" ${searching ? 'disabled' : ''}>Pular esta música</button>`}` : ''}</div></article>`;
  }

  function renderDetail(task, force = false) {
    state.task = task;
    if (!task?.report) { $('detail').hidden = true; return; }
    const signature = detailSignature(task, state.config);
    const editing = $('detail').contains(document.activeElement) && document.activeElement?.closest('.candidate-picker');
    if (!force && (signature === state.signature || editing || Date.now() < state.pointerUntil || document.querySelector('dialog[open]'))) return;
    state.signature = signature;
    const r = task.report, rows = filterRows(r.tracks, state.filter);
    const pages = Math.max(1, Math.ceil(rows.length / 25)); state.page = Math.min(state.page, pages - 1);
    const locked = Boolean(r.playlist_id || r.stage === 'creating');
    const scrollTop = state.resetList ? 0 : ($('detail').querySelector('.rows')?.scrollTop || 0);
    const tabs = [['attention','Precisam de revisão',r.pending],['not_found','Não encontradas',r.not_found],['found','Encontradas',r.found],['all','Todas',r.searched]];
    if (r.errors) tabs.splice(2,0,['error','Erros de busca',r.errors]);
    const metrics = [[r.found,'Encontradas','found',''],[r.doubtful,'Versões duvidosas','doubtful','attention'],[r.not_found,'Não encontradas','not_found','missing'],[r.added,'Adicionadas',null,'']];
    $('detail').hidden = false;
    $('detail').innerHTML = `<div class="section-title"><div><p class="eyebrow">CONFIRA SUAS MÚSICAS</p><h2>${escape(r.name)}</h2></div><button class="text-button" type="button" data-close-detail>Fechar ×</button></div><div class="metrics">${metrics.map(([count,label,target,cls]) => `<${target ? 'button type="button"' : 'div'} class="metric ${cls}" ${target ? `data-filter="${target}" aria-pressed="${state.filter === target}"` : ''}><strong>${count || 0}</strong><span>${label}</span></${target ? 'button' : 'div'}>`).join('')}</div><p class="detail-summary">${r.searched} de ${r.total} músicas pesquisadas · ${r.pending} pendentes de decisão · ${r.skipped} puladas${r.source_total !== r.total ? ` · Backup completo: ${r.source_total} músicas` : ''}</p><div class="review-tabs" aria-label="Filtrar músicas">${tabs.map(([value,label,count]) => `<button type="button" data-filter="${value}" aria-pressed="${value === state.filter}">${label}<span>${count}</span></button>`).join('')}</div><div class="rows" role="region" aria-label="Lista de músicas" tabindex="0">${rows.slice(state.page * 25,state.page * 25 + 25).map(row => rowMarkup(row,task,locked)).join('') || `<div class="review-empty"><strong>${state.filter === 'attention' && r.pending === 0 ? 'Tudo revisado por aqui.' : 'Nenhuma música neste filtro.'}</strong>${r.searched < r.total ? 'As buscas continuam. Novos resultados vão aparecer automaticamente.' : state.filter === 'attention' ? 'As versões aprovadas estão na aba Encontradas ou Todas.' : 'Você pode conferir os outros filtros.'}</div>`}</div><div class="pagination"><button class="text-button" type="button" data-page="prev" ${state.page === 0 ? 'disabled' : ''}>← Anterior</button><span>${state.page + 1} de ${pages}</span><button class="text-button" type="button" data-page="next" ${state.page === pages - 1 ? 'disabled' : ''}>Próxima →</button></div><div class="apply-area"><div><h3>${r.stage === 'complete' ? 'Sua playlist está pronta.' : r.pending ? `${r.pending} ${r.pending === 1 ? 'música precisa' : 'músicas precisam'} da sua decisão` : 'Pronto para levar sua playlist.'}</h3><p>${escape(r.error || (r.pending ? 'Escolha uma versão ou pule as músicas pendentes para continuar.' : r.stage === 'complete' ? 'A quantidade e a ordem final foram verificadas no destino.' : !state.config.connected ? 'Conecte sua conta Google para criar a playlist no YouTube Music.' : `A playlist será criada na conta ${state.config.account?.name || 'conectada'}.`))}</p></div>${r.stage === 'complete' && r.playlist_url ? `<a class="primary" href="${escape(r.playlist_url)}" target="_blank" rel="noreferrer">Abrir minha playlist <span>↗</span></a>` : !state.config.connected ? '<button class="primary" type="button" data-connect>Conectar YouTube Music <span>↗</span></button>' : `<button class="primary" type="button" data-create ${canCreate(task,state.config.connected) ? '' : 'disabled'}>${r.playlist_id ? 'Continuar importação' : 'Criar playlist no YouTube Music'} <span>→</span></button>`}</div>`;
    $('detail').querySelector('.rows').scrollTop = scrollTop;
    state.resetList = false;
  }

  async function refresh(force = false) {
    if (state.polling) {
      if (!force) return refreshFlight;
      try { await refreshFlight; } catch { /* The explicit action will fetch a fresh view below. */ }
      return refresh(true);
    }
    state.polling = true;
    refreshFlight = (async () => {
      const previousAccount = state.config?.account_id;
      state.config = await api('/config');
      if (state.config.mode === 'public' && previousAccount !== state.config.account_id) {
        const detail = $('detail'); $('tasks').appendChild(detail); detail.innerHTML = ''; detail.hidden = true;
        for (const node of nodes.values()) node.remove(); nodes.clear();
        drafts.choices.clear(); drafts.open.clear();
        state.selected = null; state.task = null; state.signature = ''; state.tasks = [];
        win.sessionStorage.removeItem('musicalot.selectedTask'); confirming = null;
        $('confirm-description').textContent = '';
        for (const dialog of document.querySelectorAll('dialog[open]')) dialog.close();
      }
      if (state.config.mode === 'public' && !state.config.logged_in) {
        state.tasks = []; renderAuth(); renderTasks(); return;
      }
      state.tasks = await api('/tasks');
      if (state.selected && !state.tasks.some(t => t.id === state.selected)) state.selected = null;
      renderAuth(); renderTasks();
      if (state.selected) {
        const identity = state.selected;
        const previous = state.task?.id === identity ? state.task.report : null;
        const revision = !force && state.config.mode === 'public' ? previous?.tracks_revision : null;
        const task = await api('/tasks/' + identity + (revision ? '?tracks_revision=' + encodeURIComponent(revision) : ''));
        if (task.report && !Array.isArray(task.report.tracks) && previous) task.report.tracks = previous.tracks;
        if (state.selected === identity) renderDetail(task,force);
      }
    })();
    try {
      await refreshFlight;
    } finally { state.polling = false; }
  }
  function closeTask() {
    state.selected = null; state.task = null; state.signature = '';
    win.sessionStorage.removeItem('musicalot.selectedTask'); $('detail').hidden = true;
    renderTasks();
  }
  async function openTask(identity, toggle = false) {
    if (toggle && state.selected === identity) { closeTask(); return; }
    $('detail').hidden = true;
    state.task = null;
    state.selected = identity; state.page = 0; state.signature = ''; state.resetList = true;
    win.sessionStorage.setItem('musicalot.selectedTask',identity);
    await refresh(true);
  }

  function googleSettings(showSetup = false) {
    if (state.config?.mode === 'public') return;
    $('google-setup').hidden = !showSetup && Boolean(state.config?.oauth_configured);
    $('google-ready').hidden = !$('google-setup').hidden;
    modal('google-dialog');
  }
  async function connectGoogle() {
    if (!state.config?.oauth_configured) {
      notice('O login Google ainda não foi ativado neste aplicativo. A configuração é feita uma vez por quem mantém o Musicalot; depois, basta escolher a conta e autorizar no Google.');
      return;
    }
    if ($('google-dialog').open) $('google-dialog').close();
    // Open synchronously inside the user gesture so browsers do not discard the popup.
    popup = win.open('about:blank','musicalot-google','width=620,height=740');
    if (popup) popup.opener = null;
    try {
      const result = await api('/auth/start',{method:'POST'});
      const url = new URL(result.url);
      if (url.protocol !== 'https:' || !(url.hostname === 'google.com' || url.hostname.endsWith('.google.com'))) throw Error('O endereço de autorização Google não é válido.');
      if (popup) popup.location.href = url.href;
      await refresh(true);
      if (!popup) notice('Abra o link Continuar na página do Google no cartão de conexão para autorizar a conta.');
    } catch (error) { popup?.close(); throw error; }
  }

  $('dismiss-notice').onclick = () => notice('');
  $('open-import').onclick = () => modal('import-dialog');
  $('open-export').onclick = () => modal('export-dialog');
  document.querySelectorAll('[data-close]').forEach(button => button.onclick = () => $(button.dataset.close).close());
  document.querySelectorAll('dialog').forEach(dialog => dialog.addEventListener('close',() => { if (state.task) renderDetail(state.task,true); }));
  $('connect').onclick = () => safe(connectGoogle);
  $('public-login').onclick = () => safe(connectGoogle);
  $('delete-account').onclick = () => modal('delete-dialog');
  $('confirm-delete').onclick = () => safe(async () => {
    const button = $('confirm-delete'); button.disabled = true;
    try { await api('/account/delete',{method:'POST'}); $('delete-dialog').close(); await refresh(true); }
    finally { button.disabled = false; }
  });
  $('open-settings').onclick = () => googleSettings();
  $('change-client').onclick = () => { $('google-setup').hidden = false; $('google-ready').hidden = true; };
  $('google-ready-connect').onclick = () => safe(connectGoogle);
  $('cancel-auth').onclick = () => safe(async () => { await api('/auth/cancel',{method:'POST'}); popup?.close(); await refresh(true); });
  $('disconnect').onclick = () => safe(async () => { await api('/auth/disconnect',{method:'POST'}); await refresh(true); });
  $('check-connection').onclick = () => safe(async () => { const button=$('check-connection'); button.disabled=true; try { await api('/auth/check',{method:'POST'}); } finally { button.disabled=false; await refresh(true); } });
  $('refresh').onclick = () => safe(() => refresh(true));

  for (const mode of ['transfer','export']) $(mode + '-form').onsubmit = event => {
    event.preventDefault();
    safe(async () => {
      notice(''); const button = event.submitter || $(mode + '-form').querySelector('button[type=submit]'); button.disabled = true;
      try {
        const sample = document.querySelector('input[name=sample]:checked')?.value;
        const task = await api('/exports',{method:'POST',body:{url:$(mode + '-url').value,transfer:mode === 'transfer',limit:mode === 'transfer' && sample ? Number(sample) : null}});
        if (mode === 'export') $('export-dialog').close();
        await openTask(task.id);
      } finally { button.disabled = false; }
    });
  };
  $('import-form').onsubmit = event => {
    event.preventDefault(); safe(async () => {
      const data = new win.FormData(); data.append('file',$('import-file').files[0]);
      const button = event.submitter || $('import-form').querySelector('button[type=submit]'); button.disabled=true;
      try { const task = await api('/imports',{method:'POST',body:data}); $('import-dialog').close(); $('import-form').reset(); await openTask(task.id); }
      finally { button.disabled=false; }
    });
  };
  $('client-form').onsubmit = event => {
    event.preventDefault(); safe(async () => {
      const data = new win.FormData(); data.append('file',$('client-file').files[0]);
      const button = event.submitter || $('client-form').querySelector('button[type=submit]'); button.disabled=true;
      try { await api('/auth/client',{method:'POST',body:data}); $('client-form').reset(); await refresh(); $('google-setup').hidden=true; $('google-ready').hidden=false; }
      finally { button.disabled=false; }
    });
  };
  $('tasks').onclick = event => {
    const open = event.target.closest('[data-task]'), action = event.target.closest('[data-action]');
    if (open) safe(() => openTask(open.dataset.task,true));
    if (action) safe(async () => {
      action.disabled=true;
      try { await api(`/tasks/${action.dataset.id}/${action.dataset.action}`,{method:'POST'}); await refresh(true); }
      finally { action.disabled=false; }
    });
  };
  $('detail').addEventListener('pointerdown',() => { state.pointerUntil = Date.now() + 600; });
  $('detail').addEventListener('toggle',event => {
    if (!event.target.matches('.candidate-picker') || !state.task) return;
    const key = drafts.key(state.task.id,Number(event.target.dataset.position));
    if (event.target.open) drafts.open.add(key); else drafts.open.delete(key);
  },true);
  $('detail').addEventListener('change',event => {
    const choice = event.target.closest('[data-choice]');
    if (!choice || !state.task) return;
    drafts.choose(state.task.id,Number(choice.dataset.choice),choice.value);
    choice.closest('.candidate-picker').querySelector('[data-approve]').disabled=['running','queued'].includes(state.task.status);
  });
  $('detail').onclick = event => {
    if (event.target.closest('[data-close-detail]')) { closeTask(); return; }
    const filter = event.target.closest('[data-filter]'), page = event.target.closest('[data-page]');
    if (filter) { state.filter=filter.dataset.filter; state.page=0; state.resetList=true; renderDetail(state.task,true); return; }
    if (page) { state.page += page.dataset.page==='next' ? 1 : -1; state.resetList=true; renderDetail(state.task,true); return; }
    if (event.target.closest('[data-connect]')) { safe(connectGoogle); return; }
    const approve = event.target.closest('[data-approve]'), skip = event.target.closest('[data-skip]');
    if (approve || skip) safe(async () => {
      const button = approve || skip, task = state.task, position = Number(button.dataset.approve || button.dataset.skip);
      const row = task.report.tracks.find(r => r.track.position === position), video_id = drafts.candidate(task.id,row);
      if (approve && !video_id) throw Error('Escolha uma versão antes de confirmar.');
      button.disabled=true;
      try { await api(`/tasks/${task.id}/review`,{method:'POST',body:skip ? {position,skip:true} : {position,video_id}}); drafts.confirmed(task.id,position); state.page=0; state.resetList=true; await refresh(true); }
      finally { button.disabled=false; }
    });
    if (event.target.closest('[data-create]')) {
      const task=state.task;
      if (!canCreate(task,state.config.connected)) return;
      confirming=task.id;
      const r=task.report;
      $('confirm-title').textContent=r.playlist_id ? 'Continuar sua importação?' : 'Criar sua playlist?';
      $('confirm-description').textContent=`${r.total-r.skipped} músicas aprovadas${r.skipped ? ' · '+r.skipped+' puladas' : ''}. Conta de destino: ${state.config.account?.name || 'YouTube Music'}.${state.config.mode === 'public' ? ' A cota diária do Google é compartilhada por todas as contas deste site.' : ''}`;
      $('confirm-create').textContent=r.playlist_id ? 'Sim, continuar importação →' : 'Sim, criar playlist →';
      modal('confirm-dialog');
    }
  };
  $('confirm-create').onclick = () => safe(async () => {
    if (!confirming || state.task?.id !== confirming || !canCreate(state.task,state.config.connected)) throw Error('Confira a operação antes de criar a playlist.');
    const button=$('confirm-create'); button.disabled=true;
    try { await api(`/tasks/${confirming}/apply`,{method:'POST',body:{confirm:true}}); confirming=null; $('confirm-dialog').close(); await refresh(true); }
    finally { button.disabled=false; }
  });

  const ready = safe(() => refresh());
  let lastPoll=0;
  if (options.poll !== false) timer=win.setInterval(() => {
    if (document.visibilityState==='hidden') return;
    if (state.config?.mode==='public' && Date.now()-lastPoll<5000) return;
    lastPoll=Date.now(); safe(() => refresh());
  },2000);
  return {state,drafts,ready,refresh,openTask,renderDetail,destroy() { if (timer) win.clearInterval(timer); }};
}
