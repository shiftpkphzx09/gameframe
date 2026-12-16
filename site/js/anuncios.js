/* GameFrame – consentimento de cookies (LGPD), Google Analytics e espaços de anúncio.
   Depois que o AdSense aprovar o site, preencha CLIENTE e os SLOTS abaixo e publique. */
{
const ANALYTICS = 'G-YYMCQQT15N';          // ID de métricas do Google Analytics 4, ex.: 'G-ABC123XYZ9' (Administrador → Fluxos de dados)
const CLIENTE = '';            // ex.: 'ca-pub-1234567890123456' (painel do AdSense → Conta → Informações da conta)
const SLOTS = {                // IDs dos blocos de anúncio criados no AdSense (Anúncios → Por bloco de anúncios)
  faixa: '',                   // horizontal, abaixo da manchete
  lateral: '',                 // retângulo, na coluna lateral
  materia: '',                 // dentro do texto da matéria
};
const CHAVE = 'gf-consentimento';
const CONTATO = 'contato@gameframe.com.br';

const ler = () => { try { return localStorage.getItem(CHAVE); } catch (e) { return null; } };
const gravar = v => { try { localStorage.setItem(CHAVE, v); } catch (e) {} };
let scriptCarregado = false;

function carregarAdSense() {
  if (!CLIENTE || scriptCarregado || ler() !== 'aceito') return;
  scriptCarregado = true;
  const s = document.createElement('script');
  s.async = true;
  s.crossOrigin = 'anonymous';
  s.src = `https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=${CLIENTE}`;
  document.head.appendChild(s);
}

/* Google Analytics: só carrega com consentimento. O site navega por #âncoras, então cada
   tela vira uma "página" (/brasil, /n-<id>…) enviada à mão a cada troca de tela. */
let gaCarregado = false;
function carregarAnalytics() {
  if (!ANALYTICS || gaCarregado || ler() !== 'aceito') return;
  gaCarregado = true;
  const s = document.createElement('script');
  s.async = true;
  s.src = `https://www.googletagmanager.com/gtag/js?id=${ANALYTICS}`;
  document.head.appendChild(s);
  window.dataLayer = window.dataLayer || [];
  window.gtag = function () { dataLayer.push(arguments); };
  gtag('js', new Date());
  gtag('config', ANALYTICS, { send_page_view: false });
  pagina();
}
function pagina() {
  if (!gaCarregado) return;
  const h = location.hash.slice(1);
  const caminho = location.pathname.replace(/index\.html$/, '') + (h || (location.pathname.endsWith('.html') ? '' : 'brasil'));
  const titulo = document.querySelector('main h1')?.textContent.trim();
  gtag('event', 'page_view', { page_location: location.origin + caminho, page_title: titulo ? `${titulo} | GameFrame` : document.title });
}

/* HTML de um espaço de anúncio: bloco do AdSense (com consentimento) ou anúncio da casa */
function anuncio(pos) {
  const real = CLIENTE && SLOTS[pos] && ler() === 'aceito';
  const miolo = real
    ? `<ins class="adsbygoogle" style="display:block" data-ad-client="${CLIENTE}" data-ad-slot="${SLOTS[pos]}" data-ad-format="${pos === 'lateral' ? 'rectangle' : 'auto'}" data-full-width-responsive="true"></ins>`
    : `<a class="casa" href="mailto:${CONTATO}?subject=Anunciar%20no%20GameFrame"><b>Anuncie no GameFrame</b><span>Lojas, eventos, times e card games: fale com a gente em ${CONTATO}</span></a>`;
  return `<aside class="anuncio anuncio-${pos}" aria-label="Publicidade"><span class="pub">Publicidade</span>${miolo}</aside>`;
}

function ativarAnuncios() {
  carregarAdSense();
  document.querySelectorAll('ins.adsbygoogle:not([data-gf])').forEach(el => {
    el.dataset.gf = '1';
    try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (e) {}
  });
}

/* aviso de cookies */
const aviso = document.getElementById('cookies');
function mostrarAviso() { if (aviso) aviso.hidden = false; }
function decidir(v) {
  gravar(v);
  if (aviso) aviso.hidden = true;
  if (v === 'aceito') { carregarAdSense(); carregarAnalytics(); window.dispatchEvent(new Event('gf-consentimento')); }
  else if (scriptCarregado || gaCarregado) location.reload(); // retirou o consentimento: recarrega sem o script do Google
}
document.getElementById('ck-aceitar')?.addEventListener('click', () => decidir('aceito'));
document.getElementById('ck-recusar')?.addEventListener('click', () => decidir('recusado'));
document.addEventListener('click', e => { if (e.target.closest('[data-cookies]')) mostrarAviso(); });
if (!ler()) mostrarAviso();
carregarAdSense();
carregarAnalytics();

window.GF = { anuncio, ativarAnuncios, pagina };
}
