import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';

const byId = id => document.getElementById(id);
const status = byId('status');
const generate = byId('generate');
const paint = byId('paint');
const upright = byId('upright');
const saved = byId('saved-model');
const importer = byId('import-glb');
const generatorModel = byId('generation-model');
const downloadWeights = byId('download-weights');
const downloadText = byId('download-text');
const deleteText = byId('delete-text');
const deleteSaved = byId('delete-saved');
const textModel = byId('text-model');
const generateImage = byId('generate-image');
const chooseCheckpoint = byId('choose-checkpoint');
const checkpointBridge = window.webkit?.messageHandlers?.chooseCheckpoint;
const views = {};
let mode = 'image';
let config = {};
let busy = false;
let displayedJob = null;
let displayedFilename = null;
let textModels = [];

function report(message, error = false) {
  status.textContent = message;
  status.classList.toggle('error', error);
}

function duration(seconds) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  return [hours && hours + ' sa', (hours || minutes) && minutes + ' dk', (seconds % 60) + ' sn']
    .filter(Boolean).join(' ');
}

function drawProgress(job) {
  const panel = byId('job-progress');
  if (!job || job.elapsed_seconds === undefined) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  const bar = byId('progress-bar');
  const complete = job.state === 'done';
  const failed = job.state === 'error';
  const measurable = job.total_steps > 0;
  const value = complete ? 100 : measurable ? Math.floor(100 * job.completed_steps / job.total_steps) : null;
  if (value === null) bar.removeAttribute('value');
  else bar.value = value;
  bar.hidden = failed;
  byId('progress-stage').textContent = complete ? 'Tamamlandı' : failed ? 'İşlem durdu' :
    measurable ? job.completed_steps + ' / ' + job.total_steps + ' adım' : 'Aşama sürüyor';
  byId('progress-percent').textContent = value === null ? '' : '%' + value;
  byId('progress-elapsed').textContent = 'Geçen ' + duration(job.elapsed_seconds);
  byId('progress-remaining').textContent = complete || failed ? '' : job.estimated_remaining_seconds == null
    ? measurable && !job.completed_steps ? 'İlk adımın süresi ölçülüyor' : 'Aşama için süre tahmini bekleniyor'
    : 'Bu aşamada kalan ≈ ' + duration(job.estimated_remaining_seconds);
}

function times(job) {
  const parts = [];
  if (job.elapsed_seconds !== undefined) parts.push('Toplam ' + duration(job.elapsed_seconds));
  if (job.weight_seconds !== undefined) parts.push('Model dosyaları ' + duration(job.weight_seconds));
  if (job.view_weight_seconds !== undefined) parts.push('Pafta dosyaları ' + duration(job.view_weight_seconds));
  if (job.geometry_seconds !== undefined) parts.push('Geometri ' + duration(job.geometry_seconds));
  return parts.join(' · ');
}

function updateButton() {
  const model = generatorModel.value;
  generate.disabled = busy || !config.engine || (mode === 'text' && !config.text) ||
    (model === 'triposr' && !config.triposr) || (model === 'wonder3d-turbo' && !config.wonder3d);
  downloadWeights.disabled = busy || !config.engine || model === 'auto';
  const textChoice = textModels.find(model => model.id === textModel.value);
  downloadText.hidden = Boolean(textChoice?.custom);
  downloadText.disabled = busy || !config.text || !textChoice || textChoice.ready;
  deleteText.disabled = busy || !config.text || (!textChoice?.ready && !textChoice?.custom);
  deleteText.textContent = textChoice?.custom ? 'Listeden kaldır' : 'Ağırlıkları sil';
  textModel.disabled = busy || !config.text;
  generateImage.disabled = busy || !config.text || Boolean(textChoice?.custom && !textChoice.ready);
  chooseCheckpoint.hidden = !checkpointBridge;
  chooseCheckpoint.disabled = busy || !config.text;
  byId('add-checkpoint').disabled = busy || !config.text;
  deleteSaved.hidden = !displayedJob;
  deleteSaved.disabled = busy || !config.engine;
  byId('text-model-state').textContent = textChoice ? (textChoice.ready ? 'Yüklü' : textChoice.custom ? 'Dosya bulunamadı' : 'İndirilebilir') : '';
  paint.hidden = !displayedJob || mode !== 'image';
  paint.disabled = busy || !config.engine;
  upright.hidden = !displayedJob || displayedFilename === 'karakter-dik.glb';
  upright.disabled = busy || !config.engine;
  saved.disabled = busy || saved.options.length < 2;
  importer.disabled = busy || !config.engine;
}

function modelHint() {
  const name = generatorModel.value;
  const hints = {
    auto: mode === 'text' ? '2.0, Stable Diffusion’ın oluşturduğu referansla çalışır.' : 'Ek açı varsa 2mv, tek görsel varsa 2.0.',
    multiview: 'Ön görünüm ve en az bir ek açı kullanır.',
    'multiview-turbo': 'Aynı açılarla 5 üretim adımı kullanır.',
    'wonder3d-turbo': config.wonder3d ? 'Tek ön görselden yerelde üç açı üretir. Dengeli ayarda pafta 12 adım sürer.' : 'Pafta motoru için güncel Meshtyic başlatıcısını aç.',
    standard: 'Ön görünümü kullanır.',
    mini: 'Ön görünümü kullanır. Ağırlığı yaklaşık 3,8 GB.',
    'mini-turbo': 'Ön görünümü ve 5 üretim adımı kullanır.',
    triposr: config.triposr ? 'Ön görünümü ve yaklaşık 1,7 GB ağırlık kullanır.' : 'TripoSR için Meshtyic başlatıcısını çalıştır.',
  };
  byId('model-hint').textContent = hints[name];
}
generatorModel.onchange = () => { modelHint(); updateButton(); };

function selectMode(next) {
  mode = next;
  for (const tab of ['image', 'text']) {
    byId(tab + '-tab').setAttribute('aria-pressed', tab === next);
    byId(tab + '-form').hidden = tab !== next;
  }
  for (const option of generatorModel.options) {
    option.disabled = next === 'text' && (option.value.startsWith('multiview') || option.value === 'wonder3d-turbo');
  }
  if (generatorModel.selectedOptions[0].disabled) generatorModel.value = 'auto';
  modelHint();
  report(next === 'text' && !config.text ? 'Yerel metin üretimi önizlemede kapalı.' : (config.preview ? 'Üretim, Mac’e kurulan sürümde çalışır.' : ''));
  updateButton();
  if (next === 'text' && config.text) refreshTextModels().catch(error => report(error.message, true));
}
byId('image-tab').onclick = () => selectMode('image');
byId('text-tab').onclick = () => selectMode('text');

function setImage(slot, file) {
  if (!file) return;
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type) || file.size > 12 * 1024 * 1024) {
    throw new Error('12 MB’a kadar PNG, JPG veya WEBP kullan.');
  }
  views[slot] = file;
  byId(slot + '-label').textContent = file.name;
  byId(slot).parentElement.classList.add('selected');
}

for (const slot of ['front', 'left', 'back']) {
  const input = byId(slot);
  input.onchange = () => {
    try { setImage(slot, input.files[0]); }
    catch (error) { report(error.message, true); }
  };
  const drop = input.parentElement;
  drop.ondragover = event => { event.preventDefault(); drop.classList.add('dragging'); };
  drop.ondragleave = () => drop.classList.remove('dragging');
  drop.ondrop = event => {
    event.preventDefault();
    drop.classList.remove('dragging');
    try { setImage(slot, event.dataTransfer.files[0]); }
    catch (error) { report(error.message, true); }
  };
}

byId('sheet').onchange = async event => {
  const sheet = event.target.files[0];
  if (!sheet) return;
  try {
    const layout = await json('/pafta.json');
    const bitmap = await createImageBitmap(sheet);
    try {
      if (Math.abs(bitmap.width / bitmap.height - layout.width / layout.height) > .02) {
        throw new Error('Paylaştığın karakter paftasının 3:2 oranlı tam görselini seç.');
      }
      for (const [slot, [first, top, last, bottom]] of Object.entries(layout.views)) {
        const canvas = document.createElement('canvas');
        canvas.width = last - first;
        canvas.height = bottom - top;
        canvas.getContext('2d').drawImage(bitmap,
          first * bitmap.width / layout.width, top * bitmap.height / layout.height,
          canvas.width * bitmap.width / layout.width, canvas.height * bitmap.height / layout.height,
          0, 0, canvas.width, canvas.height);
        const crop = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'));
        setImage(slot, new File([crop], slot + '.png', { type: 'image/png' }));
      }
    } finally { bitmap.close(); }
    report('Paylaşılan pafta düzenine göre üç görünüm hazırlandı.');
  } catch (error) { report(error.message, true); }
  event.target.value = '';
};

const viewport = byId('viewport');
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(35, 1, .1, 80);
let renderer;
let controls;
try {
  renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.3;
  viewport.append(renderer.domElement);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.minDistance = 2;
  controls.maxDistance = 13;
  controls.maxPolarAngle = Math.PI * .49;
} catch {
  byId('viewport-tip').textContent = '3D önizleme için WebGL gerekiyor.';
}

function resetCamera() {
  if (!controls) return;
  camera.position.set(4.25, 2.65, 5.9);
  controls.target.set(0, 1.17, 0);
  controls.update();
}
byId('reset').onclick = resetCamera;
resetCamera();
scene.add(new THREE.HemisphereLight(0xf2eaff, 0x403345, 2.2));
for (const [color, power, position] of [[0xe6d8ff, 4, [3, 5, 5]], [0xa491ff, 4, [-3, 2, -3]], [0xffc0c7, 1.5, [3, 4, -4]]]) {
  const light = new THREE.DirectionalLight(color, power);
  light.position.set(...position);
  scene.add(light);
}
const grid = new THREE.GridHelper(22, 39, 0x635370, 0x4e415d);
grid.material.transparent = true;
grid.material.opacity = .23;
grid.position.y = -.005;
scene.add(grid);

function sample() {
  const group = new THREE.Group();
  const shell = new THREE.MeshStandardMaterial({ color: 0x9b84df, roughness: .3, metalness: .15 });
  const edge = new THREE.MeshStandardMaterial({ color: 0xd1bcfc, roughness: .43 });
  const face = new THREE.MeshStandardMaterial({ color: 0x201931, roughness: .28 });
  const eyes = new THREE.MeshStandardMaterial({ color: 0xf8ddff, emissive: 0xe6bdff, emissiveIntensity: .6 });
  function piece(material, dimensions, position, radius = .08) {
    const mesh = new THREE.Mesh(new RoundedBoxGeometry(...dimensions, 4, radius), material);
    mesh.position.set(...position);
    group.add(mesh);
    return mesh;
  }
  piece(shell, [1.52, 1.04, .94], [0, 1.91, 0], .25);
  piece(face, [1.29, .73, .12], [0, 1.91, .459], .21);
  for (const sign of [-1, 1]) {
    piece(eyes, [.17, .26, .05], [.29 * sign, 1.99, .53], .075);
    piece(edge, [.24, .41, .52], [.78 * sign, 1.91, -.02], .115);
    piece(edge, [.28, .53, .36], [.65 * sign, .91, 0], .13).rotation.z = .24 * sign;
    piece(shell, [.39, .27, .59], [.27 * sign, .19, .03], .115);
  }
  piece(eyes, [.235, .047, .039], [0, 1.76, .532], .018);
  piece(shell, [.95, .78, .69], [0, .85, 0], .2);
  piece(edge, [.61, .38, .07], [0, .87, .335], .09);
  piece(face, [.39, .12, .065], [0, .87, .386], .045);
  piece(edge, [.08, .26, .08], [0, 2.5, 0], .035);
  const ball = new THREE.Mesh(new THREE.SphereGeometry(.12, 22, 12), eyes);
  ball.position.set(0, 2.66, 0);
  group.add(ball);
  return group;
}
let activeModel = sample();
scene.add(activeModel);

if (renderer) {
  new ResizeObserver(() => {
    const { clientWidth: width, clientHeight: height } = viewport;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }).observe(viewport);
  renderer.setAnimationLoop(() => { controls.update(); renderer.render(scene, camera); });
}

async function showModel(url) {
  if (!renderer) throw new Error('WebGL kullanılamıyor.');
  const { scene: model } = await new GLTFLoader().loadAsync(url);
  const bounds = new THREE.Box3().setFromObject(model);
  const size = bounds.getSize(new THREE.Vector3());
  const longest = Math.max(size.x, size.y, size.z);
  if (!Number.isFinite(longest) || longest <= 0) throw new Error('Model önizlemeye uygun geometri içermiyor.');
  const center = bounds.getCenter(new THREE.Vector3());
  const scale = 2.55 / longest;
  const next = new THREE.Group();
  next.add(model);
  next.scale.setScalar(scale);
  next.position.set(-center.x * scale, -bounds.min.y * scale, -center.z * scale);
  replaceModel(next);
}

function replaceModel(next) {
  scene.remove(activeModel);
  const disposed = new Set();
  activeModel.traverse(object => {
    for (const resource of [object.geometry, ...[].concat(object.material ?? [])]) {
      if (resource && !disposed.has(resource)) {
        disposed.add(resource);
        resource.dispose();
      }
    }
  });
  activeModel = next;
  scene.add(activeModel);
  resetCamera();
}

async function json(url, options) {
  let response;
  try { response = await fetch(url, options); }
  catch { throw Object.assign(new Error('Yerel sunucuya şu anda ulaşılamıyor.'), { retryable: true }); }
  let result;
  try { result = await response.json(); }
  catch {
    throw Object.assign(new Error('Yerel sunucunun yanıtı okunamadı.'), { retryable: response.ok || response.status >= 500 });
  }
  if (!response.ok) {
    throw Object.assign(new Error(result.error || 'İstek tamamlanamadı.'), { retryable: response.status >= 500 });
  }
  return result;
}

async function fetchWeights(model) {
  if (busy || !config.engine || model === 'auto') return;
  busy = true;
  updateButton();
  report('Ağırlıklar indiriliyor veya yerel önbellek denetleniyor…');
  const started = performance.now();
  const elapsed = () => Math.floor((performance.now() - started) / 1000);
  drawProgress({ state: 'running', elapsed_seconds: 0 });
  const clock = setInterval(() => drawProgress({ state: 'running', elapsed_seconds: elapsed() }), 1000);
  try {
    const result = await json('/api/weights/' + model, { method: 'POST', headers: { 'X-Forma-Request': 'local' } });
    report(result.message);
    drawProgress({ state: 'done', elapsed_seconds: elapsed() });
  } catch (error) {
    report(error.message, true);
    drawProgress({ state: 'error', elapsed_seconds: elapsed() });
  } finally { clearInterval(clock); busy = false; updateButton(); }
}
downloadWeights.onclick = () => fetchWeights(generatorModel.value);
async function refreshTextModels() {
  const data = await json('/api/text-models');
  const selected = textModel.value;
  textModels = data.models;
  textModel.replaceChildren(...textModels.map(model => new Option(model.name, model.id)));
  if (textModels.some(model => model.id === selected)) textModel.value = selected;
  byId('text-location').hidden = !data.cache;
  byId('text-cache').textContent = data.cache || '';
  updateButton();
}

downloadText.onclick = async () => {
  await fetchWeights(textModel.value);
  await refreshTextModels().catch(error => report(error.message, true));
};
textModel.onchange = updateButton;

async function registerCheckpoint(path) {
  if (!path || busy) return;
  busy = true;
  updateButton();
  try {
    const result = await json('/api/text-models', { method: 'POST',
      headers: { 'X-Forma-Request': 'local', 'Content-Type': 'application/json' },
      body: JSON.stringify({ path }) });
    await refreshTextModels();
    textModel.value = result.id;
    byId('checkpoint-path').value = '';
    report(result.message);
  } catch (error) { report(error.message, true); }
  finally { busy = false; updateButton(); }
}

byId('add-checkpoint').onclick = () => registerCheckpoint(byId('checkpoint-path').value.trim());
chooseCheckpoint.onclick = async () => {
  try { await registerCheckpoint(await checkpointBridge.postMessage({})); }
  catch (error) { report(error.message, true); }
};

function confirmDelete(message) {
  const dialog = byId('delete-dialog');
  byId('delete-question').textContent = message;
  dialog.returnValue = 'cancel';
  return new Promise(resolve => {
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'delete'), { once: true });
    dialog.showModal();
  });
}

async function deleteFile(endpoint, message, refresh) {
  if (busy || !await confirmDelete(message)) return;
  busy = true;
  updateButton();
  try {
    const result = await json(endpoint, { method: 'DELETE', headers: { 'X-Forma-Request': 'local' } });
    await refresh();
    report(result.message);
  } catch (error) { report(error.message, true); }
  finally { busy = false; updateButton(); }
}

deleteText.onclick = () => deleteFile('/api/text-models/' + textModel.value,
  textModels.find(model => model.id === textModel.value)?.custom
    ? 'Seçili checkpoint Meshtyic’in listesinden kaldırılacak.' : 'Seçili modelin ağırlıkları yerel Hugging Face önbelleğinden silinecek.',
  refreshTextModels);
deleteSaved.onclick = () => deleteFile('/api/jobs/' + displayedJob,
  'Seçili GLB ve ona ait üretilen pafta dosyaları silinecek.', async () => {
    displayedJob = null;
    displayedFilename = null;
    byId('download').hidden = true;
    byId('generated-sheet').hidden = true;
    byId('model-title').textContent = 'Stüdyo örneği';
    drawProgress(null);
    replaceModel(sample());
    await refreshLibrary();
  });

async function refreshLibrary() {
  const { models } = await json('/api/models');
  saved.replaceChildren(new Option('Kayıtlı model seç', ''));
  for (const model of models) {
    const date = new Date(model.modified * 1000).toLocaleString('tr-TR', { dateStyle: 'short', timeStyle: 'short' });
    saved.add(new Option(model.name + ' · ' + date + ' · ' + model.id.slice(0, 5), model.id));
  }
  saved.value = displayedJob || '';
  updateButton();
}

async function followJob(id) {
  let missed = 0;
  while (true) {
    let job;
    try {
      job = await json('/api/jobs/' + id);
      missed = 0;
    } catch (error) {
      if (!error.retryable) throw error;
      if (++missed > 6) throw new Error('Üretim durumu okunamadı. Uygulamayı yeniden açtığında mevcut iş tekrar sorgulanır.');
      report('Üretim durumu yeniden sorgulanıyor…');
      await new Promise(resolve => setTimeout(resolve, 2400));
      continue;
    }
    drawProgress(job);
    if (job.state === 'error') throw new Error(job.message + ' ' + times(job));
    if (job.state === 'done') {
      const link = byId('download');
      byId('image-viewer').hidden = !job.image;
      viewport.hidden = Boolean(job.image);
      byId('reset').hidden = Boolean(job.image);
      byId('viewport-tip').hidden = Boolean(job.image);
      if (job.image) {
        displayedJob = null;
        displayedFilename = null;
        byId('generated-sheet').hidden = true;
        byId('rendered-image').src = job.image;
        byId('model-title').textContent = 'Üretilen imaj';
        link.href = job.image;
        link.download = 'imaj.png';
        link.textContent = '↓ PNG indir';
        link.hidden = false;
        report(job.message + ' ' + times(job));
        return;
      }
      link.href = job.model;
      link.download = job.filename || 'karakter.glb';
      link.textContent = '↓ GLB indir';
      link.hidden = false;
      displayedJob = id;
      displayedFilename = job.filename;
      const figure = byId('generated-sheet');
      figure.hidden = !job.sheet;
      if (job.sheet) {
        byId('sheet-image').src = job.sheet;
        byId('sheet-download').href = job.sheet;
      }
      saved.value = id;
      byId('model-title').textContent = job.name || (job.filename === 'karakter-renkli.glb' ? 'Renklendirilmiş model' : 'Üretilen model');
      try {
        await showModel(job.model);
        report(job.message + ' ' + times(job));
      } catch { report('GLB hazır. 3D önizleme açılamadı. ' + times(job), true); }
      return;
    }
    report(job.message);
    await new Promise(resolve => setTimeout(resolve, 1800));
  }
}

async function submitJob(endpoint, body) {
  busy = true;
  updateButton();
  report('İşlem başlatılıyor…');
  drawProgress({ state: 'running', elapsed_seconds: 0 });
  try {
    const { id } = await json(endpoint, { method: 'POST', headers: { 'X-Forma-Request': 'local' }, body });
    await followJob(id);
    await refreshLibrary();
  } catch (error) { report(error.message, true); }
  finally { busy = false; updateButton(); }
}

byId('generator').onsubmit = async event => {
  event.preventDefault();
  if (busy || generate.disabled) return;
  if (mode === 'image' && !views.front) return report('Önden görünüm ekle.', true);
  const prompt = byId('prompt').value.trim();
  if (mode === 'text' && !prompt) return report('Karakterin için bir tarif yaz.', true);
  const body = new FormData();
  body.set('mode', mode);
  body.set('quality', byId('quality').value);
  body.set('model', generatorModel.value);
  if (mode === 'image') {
    if (generatorModel.value === 'wonder3d-turbo') body.set('front', views.front);
    else for (const [slot, file] of Object.entries(views)) body.set(slot, file);
  } else if (!addImageOptions(body, prompt)) return;
  await submitJob('/api/jobs', body);
};

function addImageOptions(body, prompt) {
  const options = { width: 'image-width', height: 'image-height', steps: 'image-steps',
    guidance_scale: 'image-guidance', seed: 'image-seed' };
  for (const [key, id] of Object.entries(options)) {
    const field = byId(id);
    if (!field.value || !field.reportValidity()) {
      report('İmaj üretim ayarlarını kontrol et.', true);
      return false;
    }
    body.set(key, field.value);
  }
  body.set('prompt', prompt);
  body.set('text_model', textModel.value);
  return true;
}

generateImage.onclick = async () => {
  if (generateImage.disabled || busy) return;
  const prompt = byId('prompt').value.trim();
  if (!prompt) return report('İmaj için bir tarif yaz.', true);
  const body = new FormData();
  body.set('mode', 'text-image');
  body.set('quality', byId('quality').value);
  if (!addImageOptions(body, prompt)) return;
  await submitJob('/api/jobs', body);
};

paint.onclick = async () => {
  if (busy || !displayedJob) return;
  if (!views.front) return report('Paftanı ya da en az bir önden görünüm yükle.', true);
  const body = new FormData();
  for (const [slot, file] of Object.entries(views)) body.set(slot, file);
  await submitJob('/api/jobs/' + displayedJob + '/paint', body);
};

upright.onclick = () => {
  if (!upright.disabled && displayedJob) {
    return submitJob('/api/jobs/' + displayedJob + '/upright', new FormData());
  }
};

saved.onchange = async () => {
  if (!saved.value || busy) {
    saved.value = displayedJob || '';
    return;
  }
  busy = true;
  updateButton();
  try { await followJob(saved.value); }
  catch (error) { report(error.message, true); }
  finally { saved.value = displayedJob || ''; busy = false; updateButton(); }
};

importer.onchange = async () => {
  const file = importer.files[0];
  importer.value = '';
  if (!file || busy) return;
  if (!file.name.toLowerCase().endsWith('.glb') || file.size > 64 * 1024 * 1024) {
    return report('64 MB’a kadar bir GLB dosyası seç.', true);
  }
  const body = new FormData();
  body.set('model', file);
  await submitJob('/api/models', body);
};
updateButton();
json('/api/config').then(async result => {
  config = result;
  busy = result.engine;
  byId('engine-label').textContent = result.preview ? 'Önizleme modu' : result.engine ? 'Yerel CPU' : 'Yerel model kurulumu gerekiyor';
  selectMode(mode);
  if (!result.engine) return;
  byId('library').hidden = false;
  try {
    const [{ id }] = await Promise.all([json('/api/jobs/latest'), refreshLibrary()]);
    if (id) await followJob(id);
    if (id && saved.value !== id) await refreshLibrary();
  } catch (error) { report(error.message, true); }
  finally { busy = false; updateButton(); }
}).catch(() => report('Uygulama sunucusuna erişilemedi.', true));
