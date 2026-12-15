{
const ED = {
  brasil: { nome: 'Brasil', desc: 'O que rola no cenário de games brasileiro' },
  mundo: { nome: 'Mundo', desc: 'A indústria de games lá fora' },
  cards: { nome: 'Card Games', desc: 'TCGs, decks, coleções e torneios' },
};
const TIPO = { rumor: 'Rumor', lancamento: 'Lançamento', anuncio: 'Anúncio', esports: 'eSports', atualizacao: 'Atualização', promocao: 'Promoção', evento: 'Evento', noticia: 'Notícia' };
const main = document.getElementById('conteudo');
const busca = document.getElementById('busca');
let todas = [];

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const seedDe = s => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);

function quando(iso) {
  const d = new Date(iso), min = Math.round((Date.now() - d) / 60000);
  if (min < 60) return `há ${Math.max(min, 1)} min`;
  if (min < 1440) return `há ${Math.round(min / 60)} h`;
  return d.toLocaleDateString('pt-BR', { day: 'numeric', month: 'short' });
}

/* capas ilustradas no estilo do guia de marca: nada de imagem copiada das fontes */
const ARTE = {
  cards: ['#6633CF', '#C1ABFF', '<g transform="rotate(-17 180 100)"><rect x="118" y="15" width="115" height="165" rx="10" fill="#180F49" stroke="#C1ABFF" stroke-width="5"/></g><g transform="rotate(12 225 100)"><rect x="167" y="16" width="116" height="170" rx="10" fill="#241250" stroke="white" stroke-width="5"/><path fill="#C1ABFF" d="M225 31L270 100L225 171L180 100Z"/><path fill="white" d="M225 53Q229 96 262 100Q229 105 225 147Q221 105 188 100Q221 96 225 53"/></g>'],
  brasil: ['#1444E9', '#578AFF', '<g transform="rotate(-12 200 100)"><path fill="#091543" stroke="white" stroke-width="6" d="M95 150L114 63Q120 36 151 36H249Q280 36 286 63L305 150Q300 187 270 165L235 132H165L130 165Q100 187 95 150Z"/><path stroke="#FFDA39" stroke-width="14" d="M153 61V113M127 87H179"/><circle fill="white" cx="234" cy="96" r="11"/><circle fill="#FFDA39" cx="259" cy="74" r="11"/></g>'],
  mundo: ['#E84829', '#FF8650', '<circle cx="208" cy="92" r="78" fill="#FFDA39"/><path fill="#8D2744" d="M0 134L90 65L200 157L312 60L400 148V200H0Z"/><path fill="#100F36" d="M0 90L100 151L177 146L194 135L201 105L208 101L215 107L220 133L275 157L400 104V200H0Z"/><path fill="#E84829" d="M210 113L166 105L139 117L170 113Z"/>'],
};
function capa(ed, id) {
  const [fundo, listra, arte] = ARTE[ed] || ARTE.brasil;
  const s = seedDe(id), dx = s % 120 - 60, vira = s % 2 ? '' : ' transform="translate(400 0) scale(-1 1)"';
  return `<svg viewBox="0 0 400 200" preserveAspectRatio="xMidYMid slice" width="100%" height="100%" role="img" aria-label="Ilustração da editoria ${esc(ED[ed]?.nome)}">
    <rect width="400" height="200" fill="${fundo}"/>
    <path stroke="${listra}" stroke-width="32" transform="translate(${dx} 0)" d="M-30 189L139 -20M12 220L206 -20M220 220L415 -20M288 220L471 -10"/>
    <g${vira}>${arte}</g></svg>`;
}

/* imagem da manchete (da fonte, com crédito) por cima da capa ilustrada, que aparece se a imagem falhar */
function midia(n, comLink) {
  const im = n.imagem;
  if (!im?.url) return capa(n.editoria, n.id);
  const cred = comLink
    ? `<a class="credito" href="${esc(im.link)}" target="_blank" rel="noopener nofollow">Imagem: ${esc(im.credito)}</a>`
    : `<span class="credito">Imagem: ${esc(im.credito)}</span>`;
  return `${capa(n.editoria, n.id)}<img src="${esc(im.url)}" alt="" loading="lazy" decoding="async" referrerpolicy="no-referrer">${cred}`;
}
document.addEventListener('error', e => {
  const t = e.target;
  if (t.tagName === 'IMG' && t.closest('.capa')) { t.nextElementSibling?.classList.contains('credito') && t.nextElementSibling.remove(); t.remove(); }
}, true);

const selo = n => `<span class="selo ${n.tipo === 'rumor' ? 'rumor' : ''}">${esc(TIPO[n.tipo] || 'Notícia')}</span>`;
const link = n => `#n-${esc(n.id)}`;
const aviso = () => todas.some(n => n.exemplo)
  ? '<p class="aviso">Conteúdo de exemplo para visualizar o layout. Ele some na primeira execução do robô de notícias.</p>' : '';

function card(n) {
  return `<a class="card" href="${link(n)}">
    <div class="capa">${midia(n)}</div>
    <p class="rotulo">${esc(ED[n.editoria]?.nome)} / ${esc(TIPO[n.tipo] || 'Notícia')}</p>
    <h3>${esc(n.titulo)}</h3><p>${esc(n.linha_fina)}</p><span class="meta">${esc(quando(n.publicado_em))}</span></a>`;
}

function lateral(lista) {
  const ult = todas.filter(n => !lista.includes(n)).slice(0, 5);
  const tags = {};
  todas.forEach(n => (n.tags || []).forEach(t => tags[t] = (tags[t] || 0) + 1));
  const top = Object.entries(tags).sort((a, b) => b[1] - a[1]).slice(0, 12);
  return `<aside class="lateral">
    <h2 class="titulo-sec">De outras editorias</h2>
    <ol class="lista">${ult.map((n, i) => `<li><a href="${link(n)}"><span class="num">${i + 1}</span><span class="meta">${esc(ED[n.editoria]?.nome)}</span><b>${esc(n.titulo)}</b></a></li>`).join('')}</ol>
    <h2 class="titulo-sec">Em alta</h2>
    <div class="tags">${top.map(([t]) => `<button type="button" data-tag="${esc(t)}">${esc(t)}</button>`).join('')}</div>
  </aside>`;
}

function paginaEditoria(ed) {
  const lista = todas.filter(n => n.editoria === ed);
  if (!lista.length) {
    main.innerHTML = `<div class="band in"><h1>${esc(ED[ed].nome)}</h1><p class="vazio">Ainda não há matérias nesta editoria. O robô publica novidades todo dia.</p></div>`;
    return;
  }
  const [d, ...resto] = lista;
  main.innerHTML = `${aviso()}<section class="faixa"><div class="hero">
      <a class="capa" href="${link(d)}" aria-hidden="true" tabindex="-1">${midia(d)}</a>
      <div><p class="rotulo">${esc(ED[ed].nome)} / ${esc(TIPO[d.tipo] || 'Notícia')}</p>
        <h1><a href="${link(d)}">${esc(d.titulo)}</a></h1>
        <p>${esc(d.linha_fina)}</p>
        <span class="meta">${esc(quando(d.publicado_em))} · ${esc(d.conferida_por || 1)} fonte(s) consultada(s)</span></div>
    </div></section>
    <div class="band"><div class="grade-wrap"><div><h2 class="titulo-sec">Últimas de ${esc(ED[ed].nome)}</h2><div class="grade">${resto.map(card).join('') || '<p class="vazio">Mais matérias em breve.</p>'}</div></div>${lateral(lista)}</div></div>`;
}

function paginaBusca(q) {
  const t = q.toLowerCase();
  const lista = todas.filter(n => [n.titulo, n.linha_fina, ...(n.tags || []), ...(n.corpo || [])].join(' ').toLowerCase().includes(t));
  main.innerHTML = `<div class="band in"><h1 class="titulo-sec">Busca: “${esc(q)}”</h1><p class="meta">${lista.length} matéria(s)</p>
    <div class="grade" style="margin-top:24px">${lista.map(card).join('') || '<p class="vazio">Nada encontrado. Tente o nome de um jogo ou empresa.</p>'}</div></div>`;
}

function paginaMateria(id) {
  const n = todas.find(x => x.id === id);
  if (!n) { main.innerHTML = '<div class="band in"><p class="vazio">Matéria não encontrada.</p><a class="voltar" href="#brasil">← Voltar para a capa</a></div>'; return; }
  const data = new Date(n.publicado_em).toLocaleString('pt-BR', { dateStyle: 'long', timeStyle: 'short' });
  main.innerHTML = `${aviso()}<article class="band"><div class="materia">
    <a class="voltar" href="#${esc(n.editoria)}">← ${esc(ED[n.editoria]?.nome)}</a>
    <div class="capa">${midia(n, true)}</div>
    ${selo(n)}
    <h1>${esc(n.titulo)}</h1>
    <p class="fina">${esc(n.linha_fina)}</p>
    <p class="meta">Redação GameFrame · ${esc(data)} · conferida em ${esc(n.conferida_por || 1)} fonte(s)</p>
    <div class="texto">${(n.corpo || []).map(p => `<p>${esc(p)}</p>`).join('')}</div>
    <div class="tags">${(n.tags || []).map(t => `<button type="button" data-tag="${esc(t)}">${esc(t)}</button>`).join('')}</div>
    <section class="fontes"><h2 class="titulo-sec">Fontes consultadas</h2>
      ${n.fontes?.length ? `<ul>${n.fontes.map(f => `<li><a href="${esc(f.link)}" rel="noopener nofollow" target="_blank">${esc(f.nome)}</a></li>`).join('')}</ul>` : '<p class="meta">Matéria de exemplo, sem fontes.</p>'}
      <p class="meta">Texto original do GameFrame, escrito a partir das fontes acima.</p></section>
  </div></article>`;
  document.title = `${n.titulo} – GameFrame`;
}

function rota() {
  const h = location.hash.slice(1) || 'brasil';
  const ed = h.startsWith('n-') ? todas.find(n => `n-${n.id}` === h)?.editoria : h;
  document.body.dataset.ed = ED[ed] ? ed : '';  // cada editoria tem as próprias cores
  document.querySelectorAll('.abas a').forEach(a => a.classList.toggle('on', a.dataset.ed === h || (h.startsWith('n-') && a.dataset.ed === todas.find(n => `n-${n.id}` === h)?.editoria)));
  document.title = 'GameFrame';
  if (h.startsWith('n-')) paginaMateria(h.slice(2));
  else if (h === 'sobre') main.innerHTML = document.getElementById('sobre-tpl').innerHTML;
  else paginaEditoria(ED[h] ? h : 'brasil');
  window.scrollTo(0, 0);
}

busca.addEventListener('input', () => {
  if (busca.value.trim().length > 1) { document.body.dataset.ed = ''; paginaBusca(busca.value.trim()); } else rota();
});
main.addEventListener('click', e => {
  const b = e.target.closest('[data-tag]');
  if (b) { busca.value = b.dataset.tag; paginaBusca(b.dataset.tag); window.scrollTo(0, 0); }
});
window.addEventListener('hashchange', () => { busca.value = ''; rota(); });

fetch('data/noticias.json', { cache: 'no-cache' })
  .then(r => r.json())
  .then(d => { todas = d.sort((a, b) => b.publicado_em.localeCompare(a.publicado_em)); rota(); })
  .catch(() => { main.innerHTML = '<div class="band in"><p class="vazio">Não deu para carregar as notícias agora. Tente de novo em instantes.</p></div>'; });
}
