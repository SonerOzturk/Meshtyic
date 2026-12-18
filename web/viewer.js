import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const byId = id => document.getElementById(id);
const status = byId('status');
const generate = byId('generate');
const paint = byId('paint');
const saved = byId('saved-model');
const importer = byId('import-glb');
const generatorModel = byId('generation-model');
const downloadWeights = byId('download-weights');
const downloadText = byId('download-text');
const deleteText = byId('delete-text');
const deleteSaved = byId('delete-saved');
const textModel = byId('text-model');
const loraModel = byId('lora-model');
const downloadLora = byId('download-lora');
const deleteLora = byId('delete-lora');
const chooseCheckpoint = byId('choose-checkpoint');
const checkpointBridge = window.webkit?.messageHandlers?.chooseCheckpoint;
const views = {};
const workflowTitles = { image: 'Görselden 3D', text: 'Metinden 3D', 'text-image': 'Metinden görsel' };
const prompts = { text: '', 'text-image': '' };
let mode = 'image';
let config = {};
let busy = false;
let displayedJob = null;
let displayedModel = null;
let displayedImage = null;
let textModels = [];
let loras = [];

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
  const textChoice = textModels.find(model => model.id === textModel.value);
  const lora = loras.find(entry => entry.id === loraModel.value);
  const textUnavailable = !config.text || Boolean(textChoice?.format_error || lora?.format_error) ||
    Boolean(textChoice?.path && !textChoice.ready) || Boolean(lora?.path && !lora.ready);
  const geometryUnavailable = (model === 'triposr' && !config.triposr) ||
    (model === 'wonder3d-turbo' && !config.wonder3d);
  generate.disabled = busy || !config.engine || (mode !== 'image' && textUnavailable) ||
    (mode !== 'text-image' && geometryUnavailable);
  downloadWeights.disabled = busy || !config.engine || model === 'auto';
  downloadText.hidden = Boolean(textChoice?.path);
  downloadText.disabled = busy || !config.text || !textChoice || textChoice.ready || Boolean(textChoice.format_error);
  deleteText.disabled = busy || !config.text || (!textChoice?.ready && !textChoice?.custom);
  deleteText.textContent = textChoice?.custom ? 'Listeden kaldır' : 'Ağırlıkları sil';
  textModel.disabled = busy || !config.text;
  loraModel.disabled = busy || !config.text;
  byId('lora-controls').hidden = !lora;
  byId('lora-state').textContent = lora ? fileState(lora) : '';
  downloadLora.hidden = Boolean(lora?.path);
  downloadLora.disabled = busy || !config.text || !lora || lora.ready || Boolean(lora.format_error);
  deleteLora.disabled = busy || !config.text || !lora;
  byId('lora-scale').disabled = busy || !config.text;
  chooseCheckpoint.hidden = !checkpointBridge;
  chooseCheckpoint.disabled = busy || !config.text;
  byId('add-checkpoint').disabled = busy || !config.text;
  byId('add-hf').disabled = busy || !config.text;
  deleteSaved.hidden = mode === 'text-image' || !displayedJob;
  deleteSaved.disabled = busy || !config.engine;
  byId('text-model-state').textContent = textChoice ? fileState(textChoice) : '';
  paint.hidden = !displayedJob || mode !== 'image';
  paint.disabled = busy || !config.engine;
  saved.disabled = busy || saved.options.length < 2;
  importer.disabled = busy || !config.engine;
}

function fileState(entry) {
  return entry.format_error || (entry.ready ? 'Yüklü' : entry.path ? 'Dosya bulunamadı' : 'İndirilebilir');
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
  const imageOnly = next === 'text-image';
  const prompt = byId('prompt');
  if (mode !== 'image') prompts[mode] = prompt.value;
  mode = next;
  for (const tab of Object.keys(workflowTitles)) {
    byId(tab + '-tab').setAttribute('aria-pressed', tab === next);
  }
  byId('image-form').hidden = next !== 'image';
  byId('text-form').hidden = next === 'image';
  byId('library').hidden = imageOnly || !config.engine;
  byId('geometry-model').hidden = imageOnly;
  byId('geometry-quality').hidden = imageOnly;
  byId('workflow-title').textContent = workflowTitles[next];
  byId('prompt-label').textContent = imageOnly ? 'Görsel tarifi' : 'Karakter tarifi';
  if (next !== 'image') prompt.value = prompts[next];
  generate.textContent = imageOnly ? 'Görsel üret' : '3D model üret';
  for (const option of generatorModel.options) {
    option.disabled = next === 'text' && (option.value.startsWith('multiview') || option.value === 'wonder3d-turbo');
  }
  if (generatorModel.selectedOptions[0].disabled) generatorModel.value = 'auto';
  modelHint();
  if (!busy) report(config.preview ? 'Üretim, kurulu Meshtyic uygulamasında çalışır.' : '');
  updateStage();
  if (next !== 'image' && config.text) refreshTextModels().catch(error => report(error.message, true));
}
for (const tab of Object.keys(workflowTitles)) byId(tab + '-tab').onclick = () => selectMode(tab);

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

let activeModel = null;

if (renderer) {
  new ResizeObserver(() => {
    const { clientWidth: width, clientHeight: height } = viewport;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }).observe(viewport);
  renderer.setAnimationLoop(() => {
    if (viewport.hidden) return;
    controls.update();
    renderer.render(scene, camera);
  });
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
  if (activeModel) {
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
  }
  activeModel = next;
  if (activeModel) scene.add(activeModel);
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
  const selectedLora = loraModel.value;
  textModels = data.models;
  loras = data.loras || [];
  textModel.replaceChildren(...textModels.map(model => new Option(model.name, model.id)));
  if (textModels.some(model => model.id === selected)) textModel.value = selected;
  loraModel.replaceChildren(new Option('Kapalı', ''), ...loras.map(lora => new Option(lora.name, lora.id)));
  if (loras.some(lora => lora.id === selectedLora)) loraModel.value = selectedLora;
  byId('text-location').hidden = !data.cache;
  byId('text-cache').textContent = data.cache || '';
  updateButton();
}

downloadText.onclick = async () => {
  await fetchWeights(textModel.value);
  await refreshTextModels().catch(error => report(error.message, true));
};
textModel.onchange = updateButton;
loraModel.onchange = updateButton;
downloadLora.onclick = async () => {
  await fetchWeights(loraModel.value);
  await refreshTextModels().catch(error => report(error.message, true));
};

async function registerModelFile(fields) {
  if (busy) return;
  const kind = byId('file-kind').value;
  busy = true;
  updateButton();
  try {
    const result = await json('/api/text-models', { method: 'POST',
      headers: { 'X-Forma-Request': 'local', 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...fields, kind }) });
    await refreshTextModels();
    (kind === 'lora' ? loraModel : textModel).value = result.id;
    if (kind === 'lora') byId('lora-library').open = true;
    byId('checkpoint-path').value = '';
    report(result.message);
  } catch (error) { report(error.message, true); }
  finally { busy = false; updateButton(); }
}

byId('add-checkpoint').onclick = () => registerModelFile({ path: byId('checkpoint-path').value.trim() });
byId('add-hf').onclick = () => registerModelFile({ repo: byId('hf-repo').value.trim(), filename: byId('hf-file').value.trim() });
chooseCheckpoint.onclick = async () => {
  try {
    const path = await checkpointBridge.postMessage({});
    if (path) await registerModelFile({ path });
  }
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
deleteLora.onclick = () => deleteFile('/api/text-models/' + loraModel.value,
  'Seçili LoRA Meshtyic’in listesinden kaldırılacak.', refreshTextModels);
deleteSaved.onclick = () => deleteFile('/api/jobs/' + displayedJob,
  'Seçili GLB ve ona ait üretilen pafta dosyaları silinecek.', async () => {
    displayedJob = null;
    displayedModel = null;
    drawProgress(null);
    replaceModel(null);
    updateStage();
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

function updateStage() {
  const imageOnly = mode === 'text-image';
  const model = imageOnly ? null : displayedModel;
  const image = imageOnly ? displayedImage : null;
  const link = byId('download');
  byId('stage').classList.toggle('image-stage', imageOnly);
  byId('viewport').hidden = !model;
  byId('stage-controls').hidden = !model || !activeModel;
  byId('image-viewer').hidden = !image;
  byId('empty-stage').hidden = Boolean(model || image);
  byId('empty-message').textContent = imageOnly ? 'Ürettiğin görsel burada görünür.' : 'Ürettiğin veya açtığın model burada görünür.';
  byId('model-title').textContent = image ? 'Üretilen görsel' : model?.title || (imageOnly ? 'Görsel önizleme' : '3D önizleme');
  link.hidden = !(image || model);
  if (image || model) {
    link.href = image || model.url;
    link.download = image ? 'imaj.png' : model.filename;
    link.textContent = image ? '↓ PNG indir' : '↓ GLB indir';
  }
  byId('generated-sheet').hidden = !model?.sheet;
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
      if (job.image) {
        displayedImage = job.image;
        byId('rendered-image').src = job.image;
        updateStage();
        report(job.message + ' ' + times(job));
        return;
      }
      displayedJob = id;
      displayedModel = {
        url: job.model, filename: job.filename || 'karakter.glb', sheet: job.sheet,
        title: job.name || (job.filename === 'karakter-renkli.glb' ? 'Renklendirilmiş model' : 'Üretilen model'),
      };
      if (job.sheet) {
        byId('sheet-image').src = job.sheet;
        byId('sheet-download').href = job.sheet;
      }
      saved.value = id;
      replaceModel(null);
      try {
        await showModel(job.model);
        report(job.message + ' ' + times(job));
      } catch { report('GLB hazır. 3D önizleme açılamadı. ' + times(job), true); }
      updateStage();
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
  if (mode !== 'image' && !prompt) return report('Üretim için bir tarif yaz.', true);
  const body = new FormData();
  body.set('mode', mode);
  body.set('quality', byId('quality').value);
  if (mode !== 'text-image') body.set('model', generatorModel.value);
  if (mode === 'image') {
    if (generatorModel.value === 'wonder3d-turbo') body.set('front', views.front);
    else for (const [slot, file] of Object.entries(views)) body.set(slot, file);
  } else if (!addImageOptions(body, prompt)) return;
  await submitJob('/api/jobs', body);
};

function addImageOptions(body, prompt) {
  const options = { width: 'image-width', height: 'image-height', steps: 'image-steps',
    guidance_scale: 'image-guidance', seed: 'image-seed', sampler: 'image-sampler',
    clip_skip: 'image-clip-skip', noise: 'image-noise' };
  for (const [key, id] of Object.entries(options)) {
    const field = byId(id);
    if (!field.value || !field.reportValidity()) {
      report('İmaj üretim ayarlarını kontrol et.', true);
      return false;
    }
    body.set(key, field.value);
  }
  body.set('prompt', prompt);
  body.set('negative_prompt', byId('image-negative').value.trim());
  body.set('text_model', textModel.value);
  if (loraModel.value) {
    const scale = byId('lora-scale');
    if (!scale.value || !scale.reportValidity()) return false;
    body.set('lora', loraModel.value);
    body.set('lora_scale', scale.value);
  }
  return true;
}

paint.onclick = async () => {
  if (busy || !displayedJob) return;
  if (!views.front) return report('Paftanı ya da en az bir önden görünüm yükle.', true);
  const body = new FormData();
  for (const [slot, file] of Object.entries(views)) body.set(slot, file);
  await submitJob('/api/jobs/' + displayedJob + '/paint', body);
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
  try {
    const [job] = await Promise.all([json('/api/jobs/latest'), refreshLibrary()]);
    if (job.state === 'running') {
      selectMode(job.workflow || mode);
      await followJob(job.id);
      if (displayedJob) await refreshLibrary();
    }
  } catch (error) { report(error.message, true); }
  finally { busy = false; updateButton(); }
}).catch(() => report('Uygulama sunucusuna erişilemedi.', true));
