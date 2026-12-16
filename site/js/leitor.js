/* GameFrame – "Ouvir matéria": leitura em voz alta com as vozes do próprio aparelho (Web Speech API).
   Experiência e preparação do texto inspiradas no Leitor Offline: destaque do trecho lido,
   velocidade ajustável, clique num parágrafo para começar dali. */
{
const fala = window.speechSynthesis;
const disponivel = !!(fala && window.SpeechSynthesisUtterance);

/* ---- preparação do texto (adaptado do speechprep.py do Leitor Offline) ---- */
const ABREV = { sr: 'senhor', sra: 'senhora', dr: 'doutor', dra: 'doutora', prof: 'professor', av: 'avenida',
  pág: 'página', pag: 'página', cap: 'capítulo', vol: 'volume', obs: 'observação', aprox: 'aproximadamente',
  etc: 'etcétera', ltda: 'limitada', cia: 'companhia', jr: 'júnior', ed: 'edição' };
const TITULOS = new Set(['sr', 'sra', 'dr', 'dra', 'prof']);
const reAbrev = new RegExp(`(^|[^\\wÀ-ÿ])(${Object.keys(ABREV).join('|')})\\.`, 'gi');
function prepararFala(t) {
  return String(t)
    .replace(/R\$\s*(\d{1,3}(?:\.\d{3})*|\d+)(?:,(\d{1,2}))?/g, (m, inteiro, cent) => {
      const v = inteiro.replace(/\./g, '');
      let s = `${v} ${v === '1' ? 'real' : 'reais'}`;
      const c = cent ? parseInt(cent.padEnd(2, '0'), 10) : 0;
      return c ? `${s} e ${c} ${c === 1 ? 'centavo' : 'centavos'}` : s;
    })
    .replace(/US\$\s*(\d+)[.,](\d{2})\b/g, (m, d, c) => `${d} dólares${+c ? ` e ${+c} centavos` : ''}`)
    .replace(/US\$\s*([\d.,]+)/g, '$1 dólares')
    // mantém o ponto quando a abreviação fecha a frase ("etc. Depois..."), para não juntar frases
    // títulos (Dr., Prof.) vêm antes de um nome; as outras abreviações podem fechar a frase ("etc. Depois...")
    .replace(reAbrev, (m, antes, a, pos, tudo) => antes + ABREV[a.toLowerCase()]
      + (!TITULOS.has(a.toLowerCase()) && /^\s*($|[A-ZÀ-Ý])/.test(tudo.slice(pos + m.length)) ? '.' : ''))
    .replace(/\bn\.?[ºo°]\s?(?=\d)/gi, 'número ')
    .replace(/(\d)\s?%/g, '$1 por cento')
    .replace(/(?:https?:\/\/|www\.)\S+?(?=[.,;:!?)]*(?:\s|$))/gi, 'link')
    .replace(/(?<=\d)\.(?=\d{3}(?:\D|$))/g, '')
    .replace(/&/g, ' e ')
    .replace(/\s[—–]\s/g, ', ')
    .replace(/[“”«»"*_#~^|\\<>{}]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}
function frases(t) {
  // divide em frases curtas: o Chrome corta falas longas
  // fim de frase = pontuação seguida de espaço (ou o fim): "59.99" e "1.200" não cortam a frase
  const partes = String(t).split(/(?<=[.!?…]["”']?)\s+/);
  return partes.map(s => s.trim()).filter(Boolean);
}

/* ---- escolha da voz: português do Brasil, preferindo as naturais ---- */
let vozes = [];
function carregarVozes() { vozes = fala ? fala.getVoices() : []; }
if (disponivel) { carregarVozes(); fala.addEventListener?.('voiceschanged', carregarVozes); }
function vozesPt() {
  const pt = vozes.filter(v => /^pt[-_]BR/i.test(v.lang));
  return pt.length ? pt : vozes.filter(v => /^pt/i.test(v.lang));
}
function melhorVoz() {
  const pt = vozesPt();
  const nota = v => (/natural|neural|online/i.test(v.name) ? 4 : 0) + (/google/i.test(v.name) ? 3 : 0)
    + (/francisca|antonio|thalita|luciana|felipe/i.test(v.name) ? 2 : 0) + (v.localService ? 0 : 1);
  return pt.sort((a, b) => nota(b) - nota(a))[0] || null;
}

/* ---- leitor ---- */
let estado = null;   // { blocos: [{el, frases}], b, f, tocando, vel, voz }
const CHAVE_VEL = 'gf-leitor-vel';

function parar() {
  if (!estado) return;
  estado.tocando = false;
  estado.token++;
  fala.cancel();
  document.querySelectorAll('.lendo').forEach(el => el.classList.remove('lendo'));
  atualizar();
}

function falarAtual() {
  const s = estado;
  if (!s.tocando) return;
  if (s.b >= s.blocos.length) { s.b = 0; s.f = 0; parar(); return; }
  const bloco = s.blocos[s.b];
  if (s.f >= bloco.frases.length) { s.b++; s.f = 0; falarAtual(); return; }
  document.querySelectorAll('.lendo').forEach(el => el !== bloco.el && el.classList.remove('lendo'));
  if (bloco.el && !bloco.el.classList.contains('lendo')) {
    bloco.el.classList.add('lendo');
    const r = bloco.el.getBoundingClientRect();
    if (r.top < 80 || r.bottom > innerHeight - 120) bloco.el.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }
  const u = new SpeechSynthesisUtterance(bloco.frases[s.f]);
  u.lang = 'pt-BR';
  if (s.voz) u.voice = s.voz;
  u.rate = s.vel;
  const token = s.token;
  u.onend = () => { if (token === s.token && s.tocando) { s.f++; falarAtual(); } };
  u.onerror = e => { if (token === s.token && e.error !== 'interrupted' && e.error !== 'canceled') { s.f++; falarAtual(); } };
  fala.speak(u);
  atualizar();
}

function tocarDe(b, f = 0) {
  const s = estado;
  s.token++;
  fala.cancel();
  s.b = b; s.f = f; s.tocando = true;
  setTimeout(falarAtual, 60);  // o cancel() do Chrome precisa de um instante
}

function atualizar() {
  const s = estado;
  if (!s?.ui) return;
  const tocando = s.tocando;
  s.ui.botao.setAttribute('aria-pressed', tocando ? 'true' : 'false');
  s.ui.botao.querySelector('span').textContent = tocando ? 'Pausar' : (s.b || s.f ? 'Continuar' : 'Ouvir matéria');
  s.ui.botao.querySelector('svg').innerHTML = tocando
    ? '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>'
    : '<path d="M7 4.5v15l13-7.5z"/>';
  const total = s.blocos.reduce((a, x) => a + x.frases.length, 0);
  const feitas = s.blocos.slice(0, s.b).reduce((a, x) => a + x.frases.length, 0) + s.f;
  s.ui.barra.style.width = `${total ? Math.min(100, (feitas / total) * 100) : 0}%`;
  const restante = Math.max(0, Math.round(s.blocos.slice(s.b).reduce((a, x) => a + x.frases.join(' ').split(/\s+/).length, 0) / (165 * s.vel)));
  s.ui.tempo.textContent = tocando || feitas ? `cerca de ${Math.max(restante, 1)} min restante${restante > 1 ? 's' : ''}` : `cerca de ${Math.max(1, Math.round(s.palavras / (165 * s.vel)))} min de leitura`;
}

/* monta o leitor na página da matéria */
function montar(artigo) {
  if (estado) parar();
  estado = null;
  const lugar = artigo?.querySelector('[data-leitor]');
  if (!lugar) return;
  if (!disponivel) { lugar.remove(); return; }

  const blocos = [];
  const add = (el, texto) => { const fs = frases(prepararFala(texto)); if (fs.length) blocos.push({ el, frases: fs }); };
  add(artigo.querySelector('h1'), artigo.querySelector('h1')?.textContent || '');
  add(artigo.querySelector('.fina'), artigo.querySelector('.fina')?.textContent || '');
  artigo.querySelectorAll('.texto > p').forEach(p => add(p, p.textContent));
  const palavras = blocos.reduce((a, x) => a + x.frases.join(' ').split(/\s+/).length, 0);

  const vel = parseFloat(localStorage.getItem(CHAVE_VEL)) || 1;
  lugar.innerHTML = `
    <button type="button" class="leitor-play" aria-pressed="false"><svg viewBox="0 0 24 24" aria-hidden="true"></svg><span>Ouvir matéria</span></button>
    <div class="leitor-info"><div class="leitor-trilho" aria-hidden="true"><div class="leitor-barra"></div></div><span class="leitor-tempo"></span></div>
    <label class="leitor-vel">Velocidade <select>${[0.75, 1, 1.25, 1.5, 1.75, 2].map(v => `<option value="${v}"${v === vel ? ' selected' : ''}>${String(v).replace('.', ',')}×</option>`).join('')}</select></label>`;
  estado = { blocos, b: 0, f: 0, tocando: false, vel, voz: melhorVoz(), token: 0, palavras,
    ui: { botao: lugar.querySelector('.leitor-play'), barra: lugar.querySelector('.leitor-barra'), tempo: lugar.querySelector('.leitor-tempo') } };
  if (!vozesPt().length && vozes.length) {
    lugar.insertAdjacentHTML('beforeend', '<p class="leitor-aviso">Seu aparelho não tem voz em português instalada; a leitura pode sair com sotaque.</p>');
  }

  estado.ui.botao.addEventListener('click', () => {
    if (!estado.voz) estado.voz = melhorVoz();
    if (estado.tocando) { estado.tocando = false; estado.token++; fala.cancel(); atualizar(); }
    else tocarDe(estado.b, estado.f);
  });
  lugar.querySelector('select').addEventListener('change', e => {
    estado.vel = parseFloat(e.target.value);
    try { localStorage.setItem(CHAVE_VEL, estado.vel); } catch (_) {}
    if (estado.tocando) tocarDe(estado.b, estado.f); else atualizar();
  });
  // clique num parágrafo durante a leitura: continua dali
  blocos.forEach((x, i) => x.el?.addEventListener('click', e => {
    if (!estado?.tocando || e.target.closest('button, a')) return;
    tocarDe(i, 0);
  }));
  atualizar();
}

addEventListener('hashchange', parar);
addEventListener('pagehide', () => fala?.cancel());

window.GFleitor = { montar, parar, prepararFala, frases };
}
