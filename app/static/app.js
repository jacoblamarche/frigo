// Les formulaires data-async partent sans recharger la page, et la liste se met à jour
// toute seule quand l'autre personne la modifie.
const liste = document.getElementById('liste');
let dragged = null;

async function refresh() {
  if (!liste) return;
  try {
    const response = await fetch(liste.dataset.src, { headers: { 'If-None-Match': liste.dataset.etag } });
    if (response.status !== 200) return;
    const html = await response.text();
    // Remplacer la carte qu'on glisse annulerait le geste : on réessaiera au prochain tour.
    if (dragged) return;
    const left = liste.querySelector('.board')?.scrollLeft;
    liste.dataset.etag = response.headers.get('ETag');
    liste.innerHTML = html;
    liste.querySelector('.board')?.scrollTo({ left, behavior: 'instant' });
    const count = liste.querySelector('[data-count]');
    const counter = document.getElementById('count');
    if (count && counter) counter.textContent = `${count.dataset.count} à acheter`;
  } catch {
    // Réseau coupé : on réessaiera au prochain tour.
  }
}

// En phase de capture, pour passer avant l'envoi asynchrone ci-dessous.
document.addEventListener('submit', (event) => {
  const message = event.target.dataset.confirm;
  if (message && !confirm(message)) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
}, true);

document.addEventListener('submit', async (event) => {
  const form = event.target;
  if (!form.matches('form[data-async]')) return;
  event.preventDefault();
  const body = new FormData(form);
  if (form.hasAttribute('data-reset')) form.reset();
  await fetch(form.action, { method: 'POST', body, headers: { 'X-Frigo-Async': '1' } });
  if (form.id === 'paste') form.classList.remove('open');
  await refresh();
});

document.addEventListener('click', (event) => {
  const toggle = event.target.closest('[data-toggle]');
  if (!toggle) return;
  event.preventDefault();
  document.getElementById(toggle.dataset.toggle).classList.toggle('open');
});

// Les ingrédients d'une recette : il reste toujours une ligne vide à la fin.
document.addEventListener('input', (event) => {
  const last = event.target.closest('[data-rows] > :last-child');
  if (!last) return;
  const blank = last.cloneNode(true);
  blank.querySelectorAll('input').forEach((input) => { input.value = ''; });
  last.after(blank);
});

// Entrée enverrait le formulaire au milieu de la saisie.
document.addEventListener('keydown', (event) => {
  const rows = event.target.closest?.('[data-rows]');
  if (!rows || event.key !== 'Enter' || event.isComposing) return;
  event.preventDefault();
  const inputs = [...rows.querySelectorAll('input')];
  inputs[inputs.indexOf(event.target) + 1]?.focus();
});

// Au téléphone, les colonnes des tâches défilent de côté et les onglets suivent.
function scrollToColumn(tab, behavior) {
  const columns = liste.querySelectorAll('.column');
  const index = [...liste.querySelectorAll('.seg a')].indexOf(tab);
  liste.querySelector('.board').scrollTo({ left: columns[index].offsetLeft - columns[0].offsetLeft, behavior });
}

function selectColumn(index) {
  const tabs = [...liste.querySelectorAll('.seg a')];
  const tab = tabs[index];
  if (tab.classList.contains('on')) return;
  tabs.forEach((t) => t.classList.toggle('on', t === tab));
  liste.dataset.src = `/taches/liste${tab.search}`;
  history.replaceState(null, '', tab.href);
  for (const chip of liste.querySelectorAll('.chip')) {
    const url = new URL(chip.href);
    url.searchParams.set('colonne', new URL(tab.href).searchParams.get('colonne'));
    chip.href = url;
  }
}

// L'événement scroll ne remonte pas : on l'écoute en phase de capture.
document.addEventListener('scroll', ({ target }) => {
  if (!target.matches?.('.board')) return;
  const range = target.scrollWidth - target.clientWidth;
  if (range > 0) selectColumn(Math.round((target.scrollLeft / range) * (target.children.length - 1)));
}, true);

document.addEventListener('click', (event) => {
  const tab = event.target.closest('.seg a');
  if (!tab || event.metaKey || event.ctrlKey) return;
  event.preventDefault();
  scrollToColumn(tab);
});

const currentTab = document.querySelector('.seg a.on');
if (currentTab) scrollToColumn(currentTab, 'instant');

// Glisser une carte est réservé à la souris : au doigt, le geste se confond avec le défilement.
document.addEventListener('dragstart', (event) => {
  const card = event.target.closest?.('.card[draggable]');
  if (!card) return;
  if (!matchMedia('(pointer: fine)').matches) {
    event.preventDefault();
    return;
  }
  dragged = card;
  card.classList.add('dragging');
  event.dataTransfer.effectAllowed = 'move';
  // Firefox ne commence pas un glissement sans données.
  event.dataTransfer.setData('text/plain', card.querySelector('.title').textContent);
});

function dropColumn(event) {
  const column = dragged && event.target.closest?.('.column');
  return column && column !== dragged.closest('.column') ? column : null;
}

function highlight(column) {
  document.querySelectorAll('.column').forEach((c) => c.classList.toggle('over', c === column));
}

document.addEventListener('dragover', (event) => {
  if (!dragged) return;
  const column = dropColumn(event);
  if (column) event.preventDefault();
  highlight(column);
});

document.addEventListener('drop', async (event) => {
  const column = dropColumn(event);
  if (!column) return;
  event.preventDefault();
  const body = new FormData();
  body.set('de', dragged.closest('.column').dataset.status);
  body.set('vers', column.dataset.status);
  const url = `/taches/${dragged.dataset.id}/deplacer`;
  dragged = null;
  await fetch(url, { method: 'POST', body, headers: { 'X-Frigo-Async': '1' } });
  await refresh();
});

document.addEventListener('dragend', () => {
  document.querySelector('.dragging')?.classList.remove('dragging');
  dragged = null;
  highlight(null);
});

setInterval(() => document.visibilityState === 'visible' && refresh(), 5000);
document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && refresh());

// Garde l'écran allumé pendant qu'on cuisine. Le navigateur relâche le verrou quand la page est
// cachée : on le redemande au retour.
const awake = document.querySelector('[data-wake]');
if (awake && 'wakeLock' in navigator) {
  const lock = () => navigator.wakeLock.request('screen').then(() => { awake.hidden = false; }, () => {});
  lock();
  document.addEventListener('visibilitychange', () => document.visibilityState === 'visible' && lock());
}

// Les coches d'une recette restent sur l'appareil : chacun suit la sienne.
const recipe = document.querySelector('[data-ticks]');
if (recipe) {
  const key = `recette-${recipe.dataset.ticks}`;
  // Une pâte peut lever 72 h au frigo.
  const KEPT_MS = 4 * 24 * 60 * 60 * 1000;
  const boxes = [...recipe.querySelectorAll('input[type=checkbox]')];
  const untick = recipe.querySelector('[data-untick]');

  // Par le texte, pour qu'une fiche corrigée en route garde ses autres coches. Le rang distingue
  // deux lignes identiques.
  const seen = new Map();
  const names = boxes.map((box) => {
    const text = `${box.closest('.steps') ? 'étape' : 'ingrédient'} ${box.closest('label').textContent.trim()}`;
    seen.set(text, (seen.get(text) ?? 0) + 1);
    return `${text} #${seen.get(text)}`;
  });

  // Safari refuse localStorage quand les cookies sont bloqués : on coche alors sans rien garder.
  const load = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(key));
      return saved && Date.now() - saved.at < KEPT_MS ? saved.ticked : [];
    } catch {
      return [];
    }
  };
  const save = () => {
    const ticked = names.filter((_, i) => boxes[i].checked);
    if (untick) untick.hidden = !ticked.length;
    try {
      if (ticked.length) localStorage.setItem(key, JSON.stringify({ at: Date.now(), ticked }));
      else localStorage.removeItem(key);
    } catch {
      // Voir load().
    }
  };

  const ticked = new Set(load());
  boxes.forEach((box, i) => { box.checked = ticked.has(names[i]); });
  if (untick) untick.hidden = !boxes.some((box) => box.checked);
  recipe.addEventListener('change', save);
  untick?.addEventListener('click', () => {
    boxes.forEach((box) => { box.checked = false; });
    save();
  });
}
