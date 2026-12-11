const $ = (selector, root = document) => root.querySelector(selector);
let activeRunId = null;
let activeReport = null;
let pollTimer = null;
let capabilityTimer = null;

const causeLabels = {
  site_error: 'Site hatası', automation_error: 'Otomasyon hatası', locator_error: 'Locator hatası',
  access_block: 'Erişim engeli', insufficient_evidence: 'Yetersiz kanıt'
};
const stateLabels = {ready: 'Doğrulandı', blocked: 'Erişim engeli', site_error: 'Site hatası', insufficient_evidence: 'Kanıt yetersiz', automation_error: 'Otomasyon hatası'};
const activeRunStates = new Set(['QUEUED', 'DISCOVERING', 'ANALYZING', 'TESTING']);
const reportRunStates = new Set(['COMPLETED', 'BLOCKED']);

function runStatusLabel(status) {
  return ({QUEUED:'Başlatılmayı bekliyor',DISCOVERING:'Devam ediyor · sayfalar keşfediliyor',ANALYZING:'Devam ediyor · analiz ediliyor',TESTING:'Devam ediyor · testler çalışıyor',COMPLETED:'Tamamlandı',BLOCKED:'Engellendi · rapor hazır',ERROR:'Hatalı analiz'})[status] || status;
}

function message(text, error = false) {
  const node = $('#form-message');
  node.textContent = text;
  node.style.color = error ? '#af4f4f' : '#23876c';
}

async function loadCapabilities() {
  try {
    const response = await fetch('/api/capabilities');
    const data = await response.json();
    const ollama = data.ollama || {};
    const telemetry = ollama.telemetry || {};
    const modelState = ollama.service === 'ready'
      ? (ollama.model_available ? `${ollama.model} hazır` : `${ollama.model} yükleniyor`)
      : 'Ollama çevrimdışı';
    const gpuState = Number.isFinite(telemetry.gpu_utilization_percent)
      ? `GPU ${telemetry.gpu_utilization_percent}% · ${formatMiB(telemetry.gpu_memory_mib)} / ${formatMiB(telemetry.gpu_total_mib)} VRAM`
      : 'GPU telemetrisi bekleniyor';
    const cpuState = Number.isFinite(telemetry.cpu_percent_of_limit)
      ? `CPU ${telemetry.cpu_percent_of_limit}% · RAM ${formatBytes(telemetry.ram_bytes)}` : 'CPU/RAM telemetrisi bekleniyor';
    const cloudState = data.openai_configured ? `OpenAI hazır · ${data.openai_model || 'model yapılandırıldı'}` : 'OpenAI anahtarı yok';
    $('#ai-capability').textContent = `${modelState} · ${gpuState} · ${cpuState} · ${cloudState}`;
  } catch (_) {
    $('#ai-capability').textContent = 'AI servis durumu alınamadı; kural tabanlı analiz kullanılabilir.';
  }
}

function formatBytes(value) { return Number.isFinite(Number(value)) ? `${(Number(value) / 1073741824).toFixed(2)} GiB` : '—'; }
function formatMiB(value) { return Number.isFinite(Number(value)) ? `${Number(value)} MiB` : '—'; }

function setLoading(runId) {
  activeRunId = runId;
  activeReport = null;
  $('#progress-panel').hidden = false;
  $('#run-spinner').hidden = false;
  $('#run-status-title').textContent = 'Analiz başlatılmayı bekliyor';
  $('#run-progress-text').textContent = 'Tarama ve test senaryoları hazırlanıyor…';
  $('#progress-bar').style.width = '18%';
  $('#empty-state').hidden = true;
  $('#report-content').hidden = true;
  $('#export-actions').hidden = true;
  clearInterval(pollTimer);
  pollTimer = setInterval(() => pollRun(runId), 1200);
  pollRun(runId);
}

async function startScan(payload, endpoint = '/api/scans') {
  message('');
  try {
    const response = await fetch(endpoint, {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'İstek tamamlanamadı.');
    setLoading(data.run_id);
    message('Analiz kuyruğa alındı.');
  } catch (error) {
    message(error.message, true);
  }
}

$('#scan-form').addEventListener('submit', (event) => {
  event.preventDefault();
  const form = new FormData(event.currentTarget);
  startScan({target_url:form.get('target_url'), max_pages:Number(form.get('max_pages')),
    max_depth:Number(form.get('max_depth')), ai_mode:form.get('ai_mode')});
});
$('#demo-run').addEventListener('click', () => startScan({ai_mode:$('#ai-mode').value}, '/api/demo-run'));

async function pollRun(runId) {
  try {
    const response = await fetch(`/api/runs/${encodeURIComponent(runId)}`);
    if (!response.ok) throw new Error('Çalışma durumu alınamadı.');
    const data = await response.json();
    const progress = data.progress || {};
    const stageNames = {QUEUED:'Başlatılmayı bekliyor',DISCOVERING:'Sayfalar keşfediliyor',ANALYZING:progress.stage === 'ai_analysis' ? 'AI yorumları hazırlanıyor' : 'Modüller analiz ediliyor',TESTING:'Testler çalışıyor'};
    $('#run-status-title').textContent = data.status === 'ANALYZING' && progress.stage === 'ai_analysis'
      ? stageNames.ANALYZING : runStatusLabel(data.status) || stageNames[data.status] || data.status;
    $('#run-progress-text').textContent = progress.current_url ? `${progress.pages_discovered || 0} sayfa bulundu · ${progress.current_url}` : `${progress.pages_discovered || 0} sayfa · ${progress.test_cases || 0} test`;
    const width = {QUEUED:8,DISCOVERING:32,ANALYZING:58,TESTING:78,COMPLETED:100,BLOCKED:100,ERROR:100}[data.status] || 20;
    $('#progress-bar').style.width = `${width}%`;
    if (reportRunStates.has(data.status) && data.result) {
      clearInterval(pollTimer); $('#run-spinner').hidden = true; activeReport = data.result; renderReport(data.result, runId); message(data.status === 'BLOCKED' ? 'Analiz engellendi; gözlenen kanıt raporlandı.' : 'Analiz tamamlandı.');
    } else if (data.status === 'ERROR') {
      clearInterval(pollTimer); $('#run-spinner').hidden = true; $('#run-status-title').textContent = runStatusLabel(data.status); $('#run-progress-text').textContent = data.error || 'Çalışma tamamlanamadı.'; $('#empty-state').hidden = false; $('#empty-state').querySelector('b').textContent = 'Analiz hatası'; $('#empty-state').querySelector('span').textContent = data.error || 'Analiz raporu üretilemedi.'; message(data.error || 'Çalışma hatası.', true);
    }
  } catch (error) { $('#run-progress-text').textContent = error.message; }
}

function renderReport(report, runId = null) {
  const summary = report.summary || {};
  const analysis = report.analysis || {};
  const crawl = report.crawl || {pages: [], edges: []};
  const modules = analysis.modules || [];
  const cases = report.test_run?.cases || [];
  activeRunId = runId || report.run_id || activeRunId;
  activeReport = report;
  $('#progress-panel').hidden = true;
  $('#empty-state').hidden = true;
  $('#report-content').hidden = false;
  $('#export-actions').hidden = false;
  $('#report-subtitle').textContent = `${report.target_url || ''} · ${new Date().toLocaleString('tr-TR')}`;
  $('#metric-pages').textContent = summary.pages ?? crawl.page_count ?? 0;
  $('#metric-tests').textContent = summary.tests ?? cases.length;
  $('#metric-pass').textContent = summary.PASS ?? 0;
  $('#metric-fail').textContent = summary.FAIL ?? 0;

  $('#module-count').textContent = modules.length;
  const siteType = analysis.site_type || {};
  $('#site-type').innerHTML = `<span>${escapeHtml(siteType.name || 'Belirsiz')}</span><small>${Math.round((siteType.confidence || 0)*100)}% güven · ${escapeHtml(sourceLabel(siteType.source))}</small>`;
  $('#modules-list').innerHTML = modules.map(module => {
    const source = module.source === 'observed' ? 'gözlendi' : 'çıkarım';
    const evidence = (module.evidence || []).slice(0, 4).join(' · ');
    return `<span class="module-chip" title="${escapeAttr(evidence)}">${escapeHtml(module.name)}<small>${Math.round((module.confidence||0)*100)}% · ${source}</small></span>`;
  }).join('') || '<span class="module-chip">Modül bulunmadı</span>';

  const coverage = report.coverage || {};
  const counts = report.test_run?.counts || {};
  const runCoverage = report.test_run?.coverage_percent || 0;
  $('#coverage-label').textContent = `${runCoverage}%`;
  $('#coverage-fill').style.width = `${Math.min(100, runCoverage)}%`;
  $('#status-breakdown').innerHTML = ['PASS','FAIL','BLOCKED','SKIP','ERROR','NOT_RUN'].map(status => `<span>${status}: <b>${counts[status]||0}</b></span>`).join('');
  const rootPage = crawl.pages?.[0] || {};
  const validation = rootPage.classification || {};
  const securityIndicators = rootPage.groups?.security_indicators || [];
  const markers = securityIndicators.map(item => item.id ? `#${item.id}` : item.class ? `.${item.class}` : '').filter(Boolean);
  const analysisStatus = report.analysis_status || (['blocked','insufficient_evidence'].includes(validation.state) ? 'BLOCKED' : 'COMPLETED');
  const stateBanner = $('#report-state-banner');
  if (analysisStatus === 'BLOCKED' || ['blocked','insufficient_evidence'].includes(validation.state)) {
    stateBanner.hidden = false;
    const location = rootPage.final_url || rootPage.url || report.target_url || '';
    const markerText = markers.length ? ` Gözlenen gösterge: ${markers.join(', ')}.` : '';
    const detail = validation.summary || 'Gerçek sayfa içeriği doğrulanamadı.';
    const prefix = validation.category === 'access_block'
      ? 'Erişim engeli veya ara doğrulama saptandı.'
      : markers.length
        ? 'Güvenlik doğrulama ara sayfası olabileceğine dair işaret bulundu; bu sınıflandırma bir çıkarımdır.'
        : 'Sayfa doğrulanamadı; erişim engeli olduğu kesinleştirilemedi.';
    stateBanner.textContent = `${prefix} HTTP ${rootPage.http_status ?? 'yanıt yok'} · Son URL: ${location}. ${detail}${markerText} Etkileşim durduruldu; doğrulama aşılmadı.`;
  } else {
    stateBanner.hidden = true;
    stateBanner.textContent = '';
  }
  $('#module-coverage-list').innerHTML = (coverage.modules || []).map(item => {
    const text = {tested:'test edildi', blocked:'engelli', skipped:'atlandı', not_generated:'test üretilmedi'}[item.state] || item.state;
    return `<div class="module-coverage-row"><span>${escapeHtml(item.name)}</span><b class="coverage-state coverage-${escapeAttr(item.state)}">${escapeHtml(text)}</b></div>`;
  }).join('') || '<div class="module-coverage-row">Keşfedilen modüller için kapsam verisi yok.</div>';

  renderSystemMap(report, modules, crawl);
  const pages = crawl.pages || [];
  $('#page-count').textContent = `${pages.length} sayfa`;
  $('#sitemap-list').innerHTML = pages.map((page,index) => {
    const validation = page.classification || {};
    const redirects = (page.redirects || []).length;
    return `<div class="sitemap-row"><span class="depth-mark">${'· '.repeat(page.depth||0)}↳</span><a href="${escapeAttr(page.url)}" target="_blank" rel="noreferrer">${escapeHtml(page.title || page.url)}</a><small><span class="state-text state-${escapeAttr(validation.state || 'unknown')}">${escapeHtml(stateLabels[validation.state] || 'Durum bilinmiyor')}</span> · HTTP ${page.http_status ?? '—'} · ${page.element_count || 0} öğe${redirects ? ` · ${redirects} yönlendirme` : ''}</small></div>`;
  }).join('') || '<div class="sitemap-row">Keşfedilebilir sayfa bulunmadı.</div>';

  const renderCases = (filter='ALL') => {
    const visible = cases.filter(item => filter === 'ALL' || item.status === filter);
    $('#tests-body').innerHTML = visible.map(item => {
      const cause = item.root_cause || {};
      const details = `<details class="case-details"><summary>Senaryo, üretim nedeni ve kanıt</summary><div><b>Amaç</b><p>${escapeHtml(item.purpose||'—')}</p><b>Üretim nedeni</b><p>${escapeHtml(item.generation_reason||'—')}</p><b>Üretim kanıtı</b><p>${escapeHtml((item.generation_evidence||[]).join(' · ')||'—')}</p><b>Ön koşullar</b><p>${escapeHtml((item.preconditions||[]).join(' · ')||'—')}</p><b>Adımlar</b><p>${escapeHtml((item.steps||[]).join(' → ')||'—')}</p><b>Beklenen</b><p>${escapeHtml(item.expected||'—')}</p><b>Gerçekleşen</b><p>${escapeHtml(item.actual||'—')}</p><b>Çalışma kanıtı</b><p>${escapeHtml((item.evidence||[]).join(' · ')||'—')}</p>${cause.category?`<b>Kök neden · ${escapeHtml(causeLabels[cause.category]||cause.category)}</b><p>${escapeHtml(cause.summary||'')} ${escapeHtml(cause.reason||'')}</p>`:''}${item.note?`<p>${escapeHtml(item.note)}</p>`:''}</div></details>`;
      return `<tr><td><span class="test-id">${escapeHtml(item.id)}</span><span class="test-module">${escapeHtml(item.module)} · ${escapeHtml(item.priority||'')}</span></td><td>${escapeHtml(item.name)}${details}</td><td><span class="status-pill status-${escapeAttr(item.status)}">${escapeHtml(item.status)}</span></td><td>${Number(item.duration_ms||0).toFixed(0)} ms</td><td>${item.screenshot?`<a class="evidence-link" href="${escapeAttr(item.screenshot)}" target="_blank" rel="noreferrer">Ekran görüntüsü ↗</a>`:escapeHtml((item.evidence||[]).slice(0,1).join('') || item.actual || '—')}</td></tr>`;
    }).join('') || '<tr><td colspan="5">Bu filtre için test yok.</td></tr>';
  };
  $('#status-filter').onchange = event => renderCases(event.target.value);
  $('#status-filter').value = 'ALL'; renderCases();

  const aiMode = analysis.ai_mode || {};
  const ai = analysis.ai_summary || {};
  if (aiMode.used === 'openai_responses') {
    $('#ai-mode-badge').textContent = 'OpenAI LLM + kurallar';
    $('#ai-summary').textContent = `${ai.summary || 'LLM özeti yok.'} LLM yorumu yalnızca kaynak gözlem kimlikleriyle sınırlandırılır; test sonucu veya iş kuralı üretmez.`;
  } else if (aiMode.used === 'ollama_local') {
    $('#ai-mode-badge').textContent = `Yerel Ollama · ${aiMode.model || 'model'}`;
    $('#ai-summary').textContent = `${ai.summary || 'Yerel AI özeti yok.'} Bu yorum öneridir; gözlem kimlikleriyle bağlıdır ve test sonuçlarını değiştirmez.`;
  } else {
    $('#ai-mode-badge').textContent = aiMode.requested ? 'Kural tabanlı · AI kullanılamadı' : 'Kural tabanlı';
    $('#ai-summary').textContent = `${analysis.ai_error || 'Gözlenen DOM ve erişilebilirlik kanıtlarından deterministik analiz yapıldı.'} ${analysis.limitations?.join(' ') || ''}`;
  }
  renderAiRuntime(analysis);
  $('#flows-list').innerHTML = (analysis.flows||[]).map(flow => `<div class="flow-row"><b>${escapeHtml(flow.name)}</b><small>${escapeHtml((flow.steps||[]).join(' → '))} · ${Math.round((flow.confidence||0)*100)}% çıkarım, davranış doğrulanmadı · ${escapeHtml(sourceLabel(flow.source))}</small></div>`).join('');

  const rootCases = cases.filter(item => item.root_cause || item.cause_category);
  $('#root-cause-list').innerHTML = rootCases.map(item => {
    const cause = item.root_cause || {category:item.cause_category, summary:item.actual, evidence:item.evidence};
    return `<div class="cause-row"><span class="cause-badge cause-${escapeAttr(cause.category)}">${escapeHtml(causeLabels[cause.category]||cause.category||'Belirsiz')}</span><b>${escapeHtml(item.id)} · ${escapeHtml(item.name)}</b><small>${escapeHtml(cause.summary||item.actual||'')}</small><small>Kanıt: ${escapeHtml((cause.evidence||item.evidence||[]).slice(0,2).join(' · ')||'—')}</small></div>`;
  }).join('') || '<div class="cause-empty">Kök neden sınıflandırması gerektiren sonuç yok.</div>';
  $('#recommendations').innerHTML = (report.recommendations||[]).map(text => `<li>${escapeHtml(text)}</li>`).join('');
  $('#healing-list').innerHTML = report.self_healing?.length ? report.self_healing.map(item => `${escapeHtml(item.original)} → ${escapeHtml(item.replacement||'manuel inceleme')} (${escapeHtml(item.decision)})`).join('<br>') : '<span>Locator değişikliği kaydı yok.</span>';
  loadHistory();
  document.querySelector('#results').scrollIntoView({behavior:'smooth',block:'start'});
}

function renderAiRuntime(analysis) {
  const mode = analysis.ai_mode || {};
  const ai = analysis.ai_summary || {};
  const resources = ai.resources || {};
  const labels = {rules:'Kural tabanlı',local:'Yerel AI · Ollama',cloud:'Bulut AI · OpenAI',ollama_local:'Yerel AI · Ollama',openai_responses:'Bulut AI · OpenAI'};
  $('#ai-run-mode').textContent = `${labels[mode.used] || 'Kural tabanlı'} · ${mode.status || 'active'}`;
  $('#ai-runtime-summary').textContent = mode.used === 'ollama_local'
    ? `${mode.model || 'Yerel model'} · ${mode.context_length || 2048} token context · Ollama API · thinking kapalı · yanıt sonrası model boşaltıldı. AI site türü önerisi: ${ai.site_type || 'yok'} · kanıt ${((ai.site_type_evidence_ids||[]).join(', ')||'yok')}.`
    : analysis.ai_error || 'Deterministik test motoru sonuçları belirledi; AI önerileri varsa ayrıca işaretlenmiştir.';
  const tokenCount = ai.tokens ? `${ai.tokens.prompt} giriş · ${ai.tokens.completion} çıkış · ${ai.tokens.total} toplam token` : 'Token bilgisi yok';
  const latency = Number.isFinite(ai.response_ms) ? `${ai.response_ms} ms` : '—';
  const gpu = resources.gpu_verified_by_ollama ? 'Ollama GPU VRAM ayırdı' : 'Ollama GPU kullanımı doğrulanamadı';
  const gpuUsage = Number.isFinite(resources.peak_gpu_utilization_percent) ? `${resources.peak_gpu_utilization_percent}% GPU` : 'GPU kullanım örneği yok';
  const vram = Number.isFinite(resources.peak_gpu_memory_mib) ? `${formatMiB(resources.peak_gpu_memory_mib)} VRAM` : 'VRAM ölçümü yok';
  const cpu = Number.isFinite(resources.peak_ollama_cpu_percent_of_limit) ? `${resources.peak_ollama_cpu_percent_of_limit}% CPU` : 'CPU ölçümü yok';
  const ram = Number.isFinite(resources.peak_ollama_ram_bytes) ? `${formatBytes(resources.peak_ollama_ram_bytes)} RAM` : 'RAM ölçümü yok';
  $('#ai-performance').innerHTML = [
    ['Aktif mod / model', `${labels[mode.used] || 'Kural tabanlı'} · ${mode.model || '—'}`],
    ['Yanıt süresi', latency], ['Token kullanımı', tokenCount], ['GPU durumu', `${gpu} · ${gpuUsage} · ${vram}`],
    ['Ollama kaynakları', `${cpu} · ${ram}`], ['JSON doğrulama', ai.json_validated ? 'Pydantic şemasından geçti' : 'Bu çalışmada uygulanmadı'],
  ].map(([label,value]) => `<div><small>${escapeHtml(label)}</small><b>${escapeHtml(value)}</b></div>`).join('');

  const refs = ids => (ids || []).map(id => `<code>${escapeHtml(id)}</code>`).join(' ');
  $('#ai-modules').innerHTML = (ai.modules || []).map(item => `<div class="ai-item"><b>${escapeHtml(item.name)} · ${escapeHtml(item.module_id)}</b><span>Model güveni ${Math.round((item.confidence||0)*100)}% · ${item.verified ? 'doğrulandı' : 'AI önerisi · doğrulanmadı'} · risk ${escapeHtml(item.risk)} · öncelik ${escapeHtml(item.priority)}</span><p>${escapeHtml(item.interpretation)}</p><small>Kanıt: ${refs(item.evidence_ids)}</small></div>`).join('') || '<div class="ai-empty">Bu raporda kanıtlı yerel AI modül önerisi yok.</div>';
  $('#ai-relations').innerHTML = (ai.relationships || []).map(item => `<div class="ai-item"><b>${escapeHtml(item.relationship)}</b><span>${Math.round((item.confidence||0)*100)}% güven · çıkarım</span><small>Kanıt: ${refs(item.evidence_ids)}</small></div>`).join('') || '<div class="ai-empty">Kanıtlı sayfa bağlantısı önerisi yok.</div>';
  $('#ai-user-flows').innerHTML = (ai.user_flows || []).map(item => `<div class="ai-item"><b>${escapeHtml(item.title)}</b><span>${escapeHtml(item.priority)} öncelik · ${escapeHtml(item.risk)} risk</span><p>${escapeHtml((item.steps||[]).join(' → '))}</p><small>Kanıt: ${refs(item.evidence_ids)} · Yürütülmedi, davranış doğrulanmadı</small></div>`).join('') || '<div class="ai-empty">Kullanıcı akışı önerisi yok.</div>';
  $('#ai-scenarios').innerHTML = (ai.scenarios || []).map(item => `<div class="ai-item"><b>${escapeHtml(item.title)}</b><span>${escapeHtml(item.module_id)} · ${escapeHtml(item.priority)} öncelik · ${escapeHtml(item.risk)} risk</span><p>${escapeHtml(item.purpose)} ${escapeHtml((item.steps||[]).join(' → '))}</p><small>Kanıt: ${refs(item.evidence_ids)} · Çalıştırılmadı</small></div>`).join('') || '<div class="ai-empty">Senaryo önerisi yok.</div>';
  $('#ai-locators').innerHTML = (ai.locator_alternatives || []).map(item => `<div class="ai-item"><b>${escapeHtml(item.strategy)}: ${escapeHtml(item.value)}</b><span>${escapeHtml(item.observed_element?.label || '')}</span><p>${escapeHtml(item.reason)}</p><small>Kanıt: ${refs(item.evidence_ids)} · Doğrulanmadı, otomatik uygulanmadı</small></div>`).join('') || '<div class="ai-empty">Locator alternatifi yok.</div>';
  $('#ai-failures').innerHTML = (ai.failure_hypotheses || []).map(item => `<div class="ai-item"><b>${escapeHtml(item.test_id)} · ${Math.round((item.confidence||0)*100)}% güven</b><p>${escapeHtml(item.hypothesis)}</p><small>Kanıt: ${refs(item.evidence_ids)} · Varsayım, kök neden değil</small></div>`).join('') || '<div class="ai-empty">AI varsayımı yok; deterministik kök nedenler ayrı gösterilir.</div>';
  const comparison = analysis.local_comparison;
  $('#ai-mode-comparison').textContent = comparison
    ? `Aynı gözlemlerde kural modülleri: ${comparison.rule_module_ids.length} · AI önerileri: ${comparison.ai_suggested_module_ids.length} · örtüşen kimlikler: ${comparison.overlap_ids.join(', ') || 'yok'} · yalnız AI: ${comparison.ai_only_ids.join(', ') || 'yok'}`
    : 'Kural ve yerel AI modül karşılaştırması için Local AI modunu seçin.';
  $('#ai-rejected-list').innerHTML = (ai.rejected_inferences || []).map(item => `<div class="ai-item"><b>${escapeHtml(item.subject)}</b><p>${escapeHtml(item.reason)}</p></div>`).join('') || `<div class="ai-empty">${escapeHtml(analysis.ai_error || 'Reddedilen veya doğrulanamayan çıkarım yok.')}</div>`;
}

function renderSystemMap(report, modules, crawl) {
  const nodes = report.system_map?.nodes || [];
  const pages = (nodes.length ? nodes.filter(node => node.type === 'page') : (crawl.pages || []).map(page => ({...page, type:'page'})));
  const edges = report.system_map?.edges || crawl.edges || [];
  $('#map-edge-count').textContent = `${edges.length} bağlantı`;
  const pageModuleIds = new Map();
  modules.forEach(module => (module.page_urls||[]).forEach(url => {
    if (!pageModuleIds.has(url)) pageModuleIds.set(url, []);
    pageModuleIds.get(url).push(module);
  }));
  $('#system-map').innerHTML = pages.map(page => {
    const pageUrl = page.url || page.id || '';
    const pageModules = page.module_ids?.map(id => modules.find(module => module.id === id)).filter(Boolean) || pageModuleIds.get(pageUrl) || [];
    const related = edges.filter(edge => edge.from === pageUrl);
    const state = page.state || page.classification?.state || 'unknown';
    return `<div class="map-page"><div class="map-page-title"><span class="map-dot map-${escapeAttr(state)}"></span><a href="${escapeAttr(pageUrl)}" target="_blank" rel="noreferrer">${escapeHtml(page.title||pageUrl)}</a><small>${escapeHtml(stateLabels[state]||'Bilinmiyor')}</small></div><div class="map-page-url">${escapeHtml(pageUrl)}</div><div class="map-module-list">${pageModules.map(module=>`<span class="map-module" title="${escapeAttr((module.evidence||[]).join(' · '))}">${escapeHtml(module.name)} · ${escapeHtml(sourceLabel(module.source))}</span>`).join('')||'<span class="map-no-modules">Modül işareti yok</span>'}</div>${related.map(edge=>`<div class="map-edge">↓ bağlantı · ${escapeHtml(edge.to)}</div>`).join('')}</div>`;
  }).join('') || '<div class="map-empty">Haritalanabilir sayfa yok.</div>';

  const elements = modules.flatMap(module => (module.elements||[]).map(item => ({...item, module_name:module.name, module_source:module.source})));
  const unique = [];
  const seen = new Set();
  for (const element of elements) {
    const key = `${element.page_url}|${element.selector}|${element.name}|${element.kind}`;
    if (!seen.has(key)) { seen.add(key); unique.push(element); }
  }
  $('#element-count').textContent = `${(crawl.element_count||0)} DOM öğesi · ${unique.length} ilişkilendirilmiş`;
  $('#element-inventory').innerHTML = unique.slice(0,24).map(item => `<div class="element-row"><b>${escapeHtml(item.name||item.kind||item.tag||'Öğe')}</b><small>${escapeHtml(item.module_name)} · ${escapeHtml(item.role||item.tag||item.kind)} · ${escapeHtml(sourceLabel(item.module_source))}</small><code>${escapeHtml(item.selector||'seçici yok')}</code></div>`).join('') || '<div class="map-empty">Modüllerle ilişkilendirilen öğe bulunmadı.</div>';
  const relationships = report.system_map?.relationships || report.analysis?.relationships || [];
  $('#relationship-list').innerHTML = relationships.slice(0,24).map(item => `<div class="relationship-row">${escapeHtml(item.from?.id||'')} <span>→ ${escapeHtml(item.type||'ilişki')} →</span> ${escapeHtml(item.to?.id||'')}</div>`).join('') || '<div class="map-empty">Sayfa/modül ilişkisi bulunmadı.</div>';
}

function sourceLabel(source) { return source === 'observed' ? 'doğrudan gözlem' : source === 'inferred' ? 'çıkarım' : 'kural'; }
function escapeHtml(value) { return String(value ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch])); }
function escapeAttr(value) { return escapeHtml(value).replace(/`/g,'&#96;'); }

function showRunError(run) {
  activeRunId = run.id;
  $('#progress-panel').hidden = false;
  $('#run-spinner').hidden = true;
  $('#run-status-title').textContent = runStatusLabel('ERROR');
  $('#run-progress-text').textContent = run.error || 'Rapor üretilemedi.';
  $('#progress-bar').style.width = '100%';
  $('#empty-state').hidden = false;
  $('#empty-state').querySelector('b').textContent = 'Analiz hatası';
  $('#empty-state').querySelector('span').textContent = run.error || 'Bu analiz için rapor üretilemedi.';
  $('#report-content').hidden = true;
  $('#export-actions').hidden = true;
}

async function loadHistory() {
  try {
    const data = await (await fetch('/api/history?limit=15')).json();
    const runs = data.runs || [];
    $('#history-list').innerHTML = runs.map(run => {
      const status = run.analysis_status || run.status;
      const action = reportRunStates.has(status) ? 'Raporu aç' : activeRunStates.has(run.status) ? 'Durumu izle' : 'Ayrıntıyı aç';
      return `<div class="history-row"><span><b>${escapeHtml(runStatusLabel(status))}</b> · ${escapeHtml(run.target_url)}</span><button data-run="${escapeAttr(run.id)}">${action} →</button></div>`;
    }).join('') || '<div class="history-row">Henüz geçmiş kaydı yok.</div>';
    $('#history-list').querySelectorAll('[data-run]').forEach(button => button.addEventListener('click', async () => {
      const response = await fetch(`/api/runs/${encodeURIComponent(button.dataset.run)}`);
      if (!response.ok) return;
      const run = await response.json();
      if (run.result) { activeReport = run.result; renderReport(run.result, run.id); }
      else if (activeRunStates.has(run.status)) setLoading(run.id);
      else if (run.status === 'ERROR') showRunError(run);
    }));
    if (!activeRunId && !activeReport) {
      const active = runs.find(run => activeRunStates.has(run.status));
      const latestReport = runs.find(run => reportRunStates.has(run.analysis_status || run.status));
      if (active) setLoading(active.id);
      else if (latestReport) {
        const response = await fetch(`/api/runs/${encodeURIComponent(latestReport.id)}`);
        if (response.ok) {
          const run = await response.json();
          if (run.result) renderReport(run.result, run.id);
        }
      } else if (runs[0]?.status === 'ERROR') showRunError(runs[0]);
    }
  } catch (_) { /* history is supplementary */ }
}

$('#refresh-history').addEventListener('click', loadHistory);
$('#export-actions').addEventListener('click', event => {
  const format = event.target.closest('[data-export]')?.dataset.export;
  if (format && activeRunId) window.location.href = `/api/runs/${encodeURIComponent(activeRunId)}/export?format=${format}`;
});
loadCapabilities();
capabilityTimer = setInterval(loadCapabilities, 10000);
loadHistory();
