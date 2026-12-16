{
const ED = {
  brasil: { nome: 'Brasil', desc: 'O que rola no cenário de games brasileiro' },
  mundo: { nome: 'Mundo', desc: 'A indústria de games lá fora' },
  cards: { nome: 'Card Games', desc: 'TCGs, decks, coleções e torneios' },
  dc500: { nome: 'Commander Duel 500', desc: 'O formato brasileiro de Magic: notícias, torneios, decks e guia' },
};
const GUIA = { dc500: 'dc500-tpl' };  // editorias que também são informativas: guia fixo no topo da aba
const TIPO = { rumor: 'Rumor', lancamento: 'Lançamento', anuncio: 'Anúncio', esports: 'eSports', atualizacao: 'Atualização', promocao: 'Promoção', evento: 'Evento', guia: 'Guia', analise: 'Análise', noticia: 'Notícia' };
const main = document.getElementById('conteudo');
const busca = document.getElementById('busca');
let todas = [];

const pub = pos => window.GF ? GF.anuncio(pos) : '';
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function quando(iso) {
  const d = new Date(iso), min = Math.round((Date.now() - d) / 60000);
  if (min < 60) return `há ${Math.max(min, 1)} min`;
  if (min < 1440) return `há ${Math.round(min / 60)} h`;
  return d.toLocaleDateString('pt-BR', { day: 'numeric', month: 'short' });
}

const capa = (ed, id) => GFcapa.capa(ed, id);

/* imagem da manchete (da fonte, com crédito) por cima da capa ilustrada, que aparece se a imagem falhar */
function midia(n, comLink) {
  const im = n.imagem;
  if (!im?.url) return capa(n.editoria, n.id);
  const cred = comLink
    ? `<a class="credito" href="${esc(im.link)}" target="_blank" rel="noopener nofollow">Imagem: ${esc(im.credito)}</a>`
    : `<span class="credito">Imagem: ${esc(im.credito)}</span>`;
  return `${capa(n.editoria, n.id)}<img src="${esc(im.url)}" alt=""${im.carta ? ' class="img-carta"' : ''} loading="lazy" decoding="async" referrerpolicy="no-referrer">${cred}`;
}
/* cartas citadas: nome destacado no texto (prévia ao passar o mouse, ampliada ao clicar) e galeria */
const JOGO = { magic: 'Magic', pokemon: 'Pokémon TCG', yugioh: 'Yu-Gi-Oh!', lorcana: 'Lorcana', onepiece: 'One Piece' };
const reEsc = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
function marcarCartas(html, cartas) {
  if (!cartas.length) return html;
  // uma passada só, nomes mais longos primeiro: "Elsa - Snow Queen" vence "Elsa" e nada fica aninhado
  const nomes = cartas.map((c, i) => [esc(c.citada || c.nome).toLowerCase(), i]);
  const alt = nomes.map(n => n[0]).sort((a, b) => b.length - a.length).map(reEsc).join('|');
  const indice = Object.fromEntries(nomes);
  return html.replace(new RegExp(`(^|[^\\w])(${alt})(?!\\w)`, 'gi'),
    (m, antes, txt) => `${antes}<button type="button" class="carta-ref" data-carta="${indice[txt.toLowerCase()]}">${txt}</button>`);
}
function galeria(cartas) {
  if (!cartas?.length) return '';
  return `<figure class="cartas"><figcaption class="titulo-sec">Cartas citadas</figcaption><div class="cartas-grade">${cartas.map((c, i) =>
    `<button type="button" class="carta" data-carta="${i}"><img src="${esc(c.imagem)}" alt="Carta ${esc(c.nome)}" loading="lazy" decoding="async" referrerpolicy="no-referrer"><span>${esc(c.nome)}</span><small>${esc(JOGO[c.jogo] || '')}</small></button>`).join('')}</div></figure>`;
}

const selo = n => `<span class="selo ${n.tipo === 'rumor' ? 'rumor' : ''}">${esc(TIPO[n.tipo] || 'Notícia')}</span>`;
const link = n => `#n-${esc(n.id)}`;
const aviso = () => todas.some(n => n.exemplo)
  ? '<p class="aviso">Conteúdo de exemplo para visualizar o layout. Ele some na primeira execução do robô de notícias.</p>' : '';

function card(n) {
  return `<a class="card" href="${link(n)}">
    <div class="capa">${midia(n)}</div>
    <p class="rotulo">${esc(ED[n.editoria]?.nome)} / ${esc(TIPO[n.tipo] || 'Notícia')}</p>
    <h3>${esc(n.titulo)}</h3><p>${esc(n.linha_fina)}</p><span class="meta">${esc(quando(n.publicado_em))}${n.cartas?.length ? ` · ${n.cartas.length} carta${n.cartas.length > 1 ? 's' : ''} na matéria` : ''}</span></a>`;
}

function lateral(lista) {
  const ult = todas.filter(n => !lista.includes(n)).slice(0, 5);
  const tags = {};
  todas.forEach(n => (n.tags || []).forEach(t => tags[t] = (tags[t] || 0) + 1));
  const top = Object.entries(tags).sort((a, b) => b[1] - a[1]).slice(0, 12);
  return `<aside class="lateral">
    ${pub('lateral')}
    <h2 class="titulo-sec">De outras editorias</h2>
    <ol class="lista">${ult.map((n, i) => `<li><a href="${link(n)}"><span class="num">${i + 1}</span><span class="meta">${esc(ED[n.editoria]?.nome)}</span><b>${esc(n.titulo)}</b></a></li>`).join('')}</ol>
    <h2 class="titulo-sec">Em alta</h2>
    <div class="tags">${top.map(([t]) => `<button type="button" data-tag="${esc(t)}">${esc(t)}</button>`).join('')}</div>
  </aside>`;
}

function paginaEditoria(ed) {
  const lista = todas.filter(n => n.editoria === ed);
  const guia = GUIA[ed] ? document.getElementById(GUIA[ed]).innerHTML : '';
  if (guia) {
    // aba informativa: guia do formato no topo, matérias logo abaixo
    main.innerHTML = `${aviso()}${guia}<div class="band"><div class="grade-wrap"><div><h2 class="titulo-sec">Matérias de ${esc(ED[ed].nome)}</h2>
      <div class="grade">${lista.map(card).join('') || '<p class="vazio">As primeiras matérias do formato chegam na próxima rodada do robô.</p>'}</div></div>${lateral(lista)}</div></div>`;
    return;
  }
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
    <div class="band faixa-pub">${pub('faixa')}</div>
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
    <div class="leitor" data-leitor role="group" aria-label="Ouvir a matéria em voz alta"></div>
    <div class="texto">${(n.corpo || []).map((p, i) => `<p>${marcarCartas(esc(p), n.cartas || [])}</p>${i === 0 ? galeria(n.cartas) : ''}${i === 1 && n.corpo.length > 2 ? pub('materia') : ''}`).join('')}</div>
    ${(n.corpo || []).length <= 2 ? pub('materia') : ''}
    <div class="tags">${(n.tags || []).map(t => `<button type="button" data-tag="${esc(t)}">${esc(t)}</button>`).join('')}</div>
    <section class="fontes"><h2 class="titulo-sec">Fontes consultadas</h2>
      ${n.fontes?.length ? `<ul>${n.fontes.map(f => `<li><a href="${esc(f.link)}" rel="noopener nofollow" target="_blank">${esc(f.nome)}</a></li>`).join('')}</ul>` : '<p class="meta">Matéria de exemplo, sem fontes.</p>'}
      <p class="meta">Texto original do GameFrame, escrito a partir das fontes acima.</p></section>
  </div></article>`;
  document.title = `${n.titulo} – GameFrame`;
  cartasAbertas = n.cartas || [];
  window.GFleitor?.montar(main.querySelector('.materia'));
}

let cartasAbertas = [];
const visor = document.getElementById('visor-carta');
const previa = document.getElementById('previa-carta');
function abrirCarta(i) {
  const c = cartasAbertas[i];
  if (!c || !visor) return;
  visor.querySelector('img').src = c.imagem;
  visor.querySelector('img').alt = `Carta ${c.nome}`;
  visor.querySelector('h2').textContent = c.nome;
  const a = visor.querySelector('a');
  a.href = c.link; a.textContent = `${JOGO[c.jogo] || ''} · Imagem: ${c.credito}`;
  visor.showModal();
}
visor?.addEventListener('click', e => { if (e.target === visor || e.target.closest('[data-fechar]')) visor.close(); });
/* prévia ao passar o mouse (só em telas com mouse) */
if (previa && matchMedia('(hover: hover)').matches) {
  main.addEventListener('mouseover', e => {
    const b = e.target.closest('.carta-ref');
    if (!b) return;
    const c = cartasAbertas[b.dataset.carta];
    if (!c) return;
    previa.src = c.imagem;
    const r = b.getBoundingClientRect(), alto = 340, larg = 244;
    previa.style.left = `${Math.min(Math.max(8, r.left), innerWidth - larg - 8)}px`;
    previa.style.top = `${r.top > alto + 16 ? r.top - alto - 8 : r.bottom + 8}px`;
    previa.hidden = false;
  });
  main.addEventListener('mouseout', e => { if (e.target.closest('.carta-ref')) previa.hidden = true; });
  addEventListener('scroll', () => { previa.hidden = true; }, { passive: true });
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
  window.GF?.ativarAnuncios();
  window.GF?.pagina?.();
  window.scrollTo(0, 0);
}

busca.addEventListener('input', () => {
  if (busca.value.trim().length > 1) { document.body.dataset.ed = ''; paginaBusca(busca.value.trim()); } else rota();
});
main.addEventListener('click', e => {
  const carta = e.target.closest('[data-carta]');
  if (carta) { if (previa) previa.hidden = true; abrirCarta(carta.dataset.carta); return; }
  const b = e.target.closest('[data-tag]');
  if (b) { busca.value = b.dataset.tag; paginaBusca(b.dataset.tag); window.scrollTo(0, 0); }
});
window.addEventListener('hashchange', () => { busca.value = ''; rota(); });
window.addEventListener('gf-consentimento', () => todas.length && rota());  // aceitou cookies: troca os espaços pelos anúncios

fetch('data/noticias.json', { cache: 'no-cache' })
  .then(r => r.json())
  // ocultas: removidas pelo admin (ficam no arquivo para o robô não publicar de novo); fixadas: no topo
  .then(d => { todas = d.filter(n => !n.oculta).sort((a, b) => (b.fixada ? 1 : 0) - (a.fixada ? 1 : 0) || b.publicado_em.localeCompare(a.publicado_em)); rota(); })
  .catch(() => { main.innerHTML = '<div class="band in"><p class="vazio">Não deu para carregar as notícias agora. Tente de novo em instantes.</p></div>'; });
}
