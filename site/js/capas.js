/* GameFrame – capas ilustradas (estilo do guia de marca), usadas na capa do site e nas páginas de matéria.
   Também troca uma imagem de manchete que falhou pela capa ilustrada. */
{
const NOMES = { brasil: 'Brasil', mundo: 'Mundo', cards: 'Card Games', dc500: 'Commander Duel 500' };
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const seedDe = s => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7);

const ARTE = {
  // Commander Duel 500: duas cartas frente a frente (1x1) e o teto de R$500
  dc500: ['#0E7C66', '#3FC8A6', '<g transform="rotate(-14 150 100)"><rect x="96" y="22" width="104" height="150" rx="10" fill="#08372E" stroke="white" stroke-width="5"/><path fill="#3FC8A6" d="M148 52L176 97L148 142L120 97Z"/></g><g transform="rotate(14 252 100)"><rect x="200" y="22" width="104" height="150" rx="10" fill="#0A4A3D" stroke="#FFDA39" stroke-width="5"/><path fill="#FFDA39" d="M252 52L280 97L252 142L224 97Z"/></g><rect x="148" y="150" width="104" height="38" rx="19" fill="#FFDA39"/><text x="200" y="176" text-anchor="middle" font-family="Arial, sans-serif" font-weight="bold" font-size="22" fill="#08372E">R$500</text>'],
  cards: ['#6633CF', '#C1ABFF', '<g transform="rotate(-17 180 100)"><rect x="118" y="15" width="115" height="165" rx="10" fill="#180F49" stroke="#C1ABFF" stroke-width="5"/></g><g transform="rotate(12 225 100)"><rect x="167" y="16" width="116" height="170" rx="10" fill="#241250" stroke="white" stroke-width="5"/><path fill="#C1ABFF" d="M225 31L270 100L225 171L180 100Z"/><path fill="white" d="M225 53Q229 96 262 100Q229 105 225 147Q221 105 188 100Q221 96 225 53"/></g>'],
  brasil: ['#1444E9', '#578AFF', '<g transform="rotate(-12 200 100)"><path fill="#091543" stroke="white" stroke-width="6" d="M95 150L114 63Q120 36 151 36H249Q280 36 286 63L305 150Q300 187 270 165L235 132H165L130 165Q100 187 95 150Z"/><path stroke="#FFDA39" stroke-width="14" d="M153 61V113M127 87H179"/><circle fill="white" cx="234" cy="96" r="11"/><circle fill="#FFDA39" cx="259" cy="74" r="11"/></g>'],
  mundo: ['#E84829', '#FF8650', '<circle cx="208" cy="92" r="78" fill="#FFDA39"/><path fill="#8D2744" d="M0 134L90 65L200 157L312 60L400 148V200H0Z"/><path fill="#100F36" d="M0 90L100 151L177 146L194 135L201 105L208 101L215 107L220 133L275 157L400 104V200H0Z"/><path fill="#E84829" d="M210 113L166 105L139 117L170 113Z"/>'],
};

function capa(ed, id) {
  const [fundo, listra, arte] = ARTE[ed] || ARTE.brasil;
  const s = seedDe(id), dx = s % 120 - 60, vira = s % 2 ? '' : ' transform="translate(400 0) scale(-1 1)"';
  return `<svg viewBox="0 0 400 200" preserveAspectRatio="xMidYMid slice" width="100%" height="100%" role="img" aria-label="Ilustração da editoria ${esc(NOMES[ed])}">
    <rect width="400" height="200" fill="${fundo}"/>
    <path stroke="${listra}" stroke-width="32" transform="translate(${dx} 0)" d="M-30 189L139 -20M12 220L206 -20M220 220L415 -20M288 220L471 -10"/>
    <g${vira}>${arte}</g></svg>`;
}

/* imagem de manchete que não carregou, ou pequena demais (ficaria borrada esticada): some, junto
   com o crédito, e fica a capa ilustrada. Imagens de carta são verticais e menores por natureza. */
const tirar = t => {
  if (t.nextElementSibling?.classList.contains('credito')) t.nextElementSibling.remove();
  t.remove();
};
document.addEventListener('error', e => {
  const t = e.target;
  if (t.tagName === 'IMG' && t.closest('.capa')) tirar(t);
}, true);
document.addEventListener('load', e => {
  const t = e.target;
  if (t.tagName === 'IMG' && t.closest('.capa') && !t.classList.contains('img-carta') && t.naturalWidth < 480) tirar(t);
}, true);

/* páginas estáticas: <div class="capa" data-capa="brasil" data-id="..."> recebe a ilustração por baixo da imagem */
/* (este arquivo é carregado no <head>, para o aviso de erro de imagem já estar ativo) */
const preencher = () => document.querySelectorAll('[data-capa]:not([data-ok])').forEach(el => {
  el.dataset.ok = '1';
  el.insertAdjacentHTML('afterbegin', capa(el.dataset.capa, el.dataset.id));
});
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', preencher); else preencher();

window.GFcapa = { capa, esc };
}
