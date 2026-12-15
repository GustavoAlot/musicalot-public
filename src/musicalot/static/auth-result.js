const status = new URLSearchParams(location.search).get('status');
const messages = {
  connected: ['Conta conectada.', 'Você já pode voltar à transferência e criar a playlist depois de revisar as músicas.'],
  verify: ['Acesso autorizado pelo Google.', 'Falta validar o acesso ao YouTube Music. Volte ao Musicalot e clique em Verificar conexão.'],
  failed: ['A conexão não foi concluída.', 'Volte ao Musicalot para ver a orientação e tente conectar novamente.'],
};
const [title, message] = messages[status] || ['Conexão Google', 'Volte ao Musicalot para acompanhar a conexão.'];
document.getElementById('result-title').textContent = title;
document.getElementById('result-message').textContent = message;
document.getElementById('close-window').onclick = () => window.close();
history.replaceState(null, '', location.pathname);
