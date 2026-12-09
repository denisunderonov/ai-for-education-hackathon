(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const state = { quizzes: [], quiz: null, current: 0, answers: {}, result: null, startedAt: 0, quizId: null };
  const API = '/api';

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function showNotice(message, type = 'error') {
    const box = $('notice'); box.textContent = message; box.className = `notice ${type}`;
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
  function clearNotice() { $('notice').className = 'notice hidden'; $('notice').textContent = ''; }
  async function api(path, options = {}) {
    const response = await fetch(`${API}${path}`, options);
    let payload;
    try { payload = await response.json(); } catch { payload = {}; }
    if (!response.ok) throw new Error(payload?.error?.message || `Ошибка запроса (${response.status})`);
    return payload;
  }
  function setView(name) {
    document.querySelectorAll('.view').forEach(v => v.classList.add('hidden'));
    $(`view-${name}`).classList.remove('hidden');
    document.querySelectorAll('.nav-link').forEach(b => b.classList.toggle('active', b.dataset.view === name));
    clearNotice();
    if (name === 'home') loadQuizzes();
    if (name === 'analytics') loadAnalytics();
  }
  function difficultySummary(quiz) {
    const dist = quiz.settings?.difficulty_distribution;
    if (!dist) return '';
    return ['easy','medium','hard'].filter(k => Number(dist[k]) > 0).map(k => `${({easy:'Лёгкие',medium:'Средние',hard:'Сложные'})[k]}: ${dist[k]}`).join(' · ');
  }
  async function loadQuizzes() {
    const list = $('quiz-list'); list.replaceChildren(element('div','loading-card','Загружаем тесты…'));
    $('empty-quizzes').classList.add('hidden');
    try {
      const data = await api('/quizzes'); state.quizzes = Array.isArray(data.quizzes) ? data.quizzes : [];
      list.replaceChildren();
      if (!state.quizzes.length) { $('empty-quizzes').classList.remove('hidden'); return; }
      state.quizzes.forEach(q => {
        const card = element('article','quiz-card');
        card.append(element('h3','',q.title || 'Без названия'));
        card.append(element('p','',q.source_document || 'Учебный тест'));
        const footer = element('div','quiz-card-footer');
        footer.append(element('span','quiz-card-meta',`Версия ${q.schema_version || '—'}${q.created_at ? ` · ${formatDate(q.created_at)}` : ''}`));
        const button = element('button','btn btn-primary','Начать'); button.type = 'button'; button.addEventListener('click', () => openQuiz(q.quiz_id));
        footer.append(button); card.append(footer); list.append(card);
      });
      const requested = new URLSearchParams(location.search).get('quiz_id');
      if (requested && state.quizzes.some(q => q.quiz_id === requested)) openQuiz(requested);
    } catch (error) { list.replaceChildren(element('div','loading-card',error.message)); showNotice(error.message); }
  }
  function formatDate(value) { const date = new Date(value); return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('ru-RU'); }
  async function openQuiz(id) {
    state.quizId = id; state.quiz = null; state.current = 0; state.answers = {}; state.result = null;
    setView('quiz'); $('quiz-loading').classList.remove('hidden'); $('quiz-workspace').classList.add('hidden');
    try {
      // This endpoint returns the learner-safe projection: no answer key or explanations.
      state.quiz = await api(`/quizzes/${encodeURIComponent(id)}`);
      if (!Array.isArray(state.quiz.questions) || !state.quiz.questions.length) throw new Error('В тесте нет вопросов.');
      state.startedAt = Date.now();
      $('quiz-title').textContent = state.quiz.title || 'Тест';
      $('quiz-description').textContent = state.quiz.description || '';
      $('quiz-count').textContent = `${state.quiz.questions.length} вопросов`;
      const summary = difficultySummary(state.quiz);
      $('quiz-difficulty').textContent = summary || 'Сложность указана по вопросам';
      $('quiz-loading').classList.add('hidden'); $('quiz-workspace').classList.remove('hidden');
      renderQuestion();
      history.replaceState(null, '', `/?quiz_id=${encodeURIComponent(id)}`);
    } catch (error) { $('quiz-loading').textContent = error.message; showNotice(error.message); }
  }
  function renderQuestion() {
    const q = state.quiz.questions[state.current], total = state.quiz.questions.length;
    $('question-number').textContent = `ВОПРОС ${state.current + 1}`;
    $('question-level').textContent = ({easy:'Лёгкий',medium:'Средний',hard:'Сложный'})[q.difficulty] || 'Вопрос';
    $('question-text').textContent = q.question || '';
    $('progress-label').textContent = `Вопрос ${state.current + 1} из ${total}`;
    $('progress-fill').style.width = `${((state.current + 1) / total) * 100}%`;
    const options = $('options-list'); options.replaceChildren();
    (Array.isArray(q.options) ? q.options : []).forEach((option, index) => {
      const label = element('label',`option${state.answers[q.id] === index ? ' selected' : ''}`);
      const radio = document.createElement('input'); radio.type = 'radio'; radio.name = `answer-${q.id}`; radio.value = String(index); radio.checked = state.answers[q.id] === index;
      radio.addEventListener('change', () => { state.answers[q.id] = index; renderQuestion(); });
      label.append(radio, element('span','option-text',option)); options.append(label);
    });
    $('prev-btn').disabled = state.current === 0;
    $('next-btn').classList.toggle('hidden', state.current === total - 1);
    $('submit-btn').classList.toggle('hidden', state.current !== total - 1);
    $('answered-count').textContent = `Отвечено: ${Object.keys(state.answers).length} из ${total}`;
  }
  async function submitQuiz() {
    if (!state.quiz || !state.quizId) return;
    $('submit-btn').disabled = true; $('submit-btn').textContent = 'Отправляем…';
    try {
      const payload = { answers: Object.fromEntries(state.quiz.questions.map(q => [q.id, Object.hasOwn(state.answers, q.id) ? state.answers[q.id] : null])) };
      // The browser sends selections only. Python Core calculates and persists the result.
      const response = await api(`/quizzes/${encodeURIComponent(state.quizId)}/attempts`, {
        method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(payload)
      });
      state.result = response.result; state.attemptId = response.attempt_id;
      renderResults(); setView('results');
    } catch (error) { showNotice(error.message); }
    finally { $('submit-btn').disabled = false; $('submit-btn').textContent = 'Завершить тест'; }
  }
  function renderResults() {
    const r = state.result, total = r.total_questions || state.quiz.questions.length;
    $('score-percentage').textContent = `${Number(r.score || 0).toLocaleString('ru-RU')}%`;
    $('result-summary').textContent = `Правильных ответов: ${r.correct_answers} из ${total}. Попытка сохранена в LearnLoop.`;
    $('correct-count').textContent = r.correct_answers ?? 0;
    $('incorrect-count').textContent = r.incorrect_answers ?? 0;
    $('unanswered-count').textContent = r.unanswered_questions ?? 0;
    $('attempt-id').textContent = state.attemptId ? `ID попытки: ${state.attemptId}` : '';
    const byId = new Map((r.question_results || []).map(item => [item.question_id, item]));
    const review = $('question-review'); review.replaceChildren();
    state.quiz.questions.forEach((q, index) => {
      const item = byId.get(q.id); if (!item) return;
      const card = element('article',`review-card ${item.is_correct ? 'correct' : 'incorrect'}`);
      card.append(element('h3','',`Вопрос ${index + 1}. ${q.question}`));
      const selected = item.selected_answer === null || item.selected_answer === undefined ? 'Нет ответа' : q.options[item.selected_answer];
      const correct = q.options[item.correct_answer] ?? `Вариант ${Number(item.correct_answer) + 1}`;
      const yourLine = element('p','review-line'); yourLine.append(document.createTextNode('Ваш ответ: '), element('strong',item.is_correct ? 'answer-good' : 'answer-bad',selected)); card.append(yourLine);
      if (!item.is_correct) { const correctLine = element('p','review-line'); correctLine.append(document.createTextNode('Правильный ответ: '),element('strong','answer-good',correct)); card.append(correctLine); }
      if (item.explanation) card.append(element('div','explanation',item.explanation));
      review.append(card);
    });
  }
  async function loadAnalytics() {
    const root = $('analytics-content'); root.replaceChildren(element('div','loading-card','Загружаем аналитику…'));
    try {
      const a = await api('/analytics'); root.replaceChildren();
      // Повторным прохождением считаем только тест, у которого больше одной попытки.
      const retakes = Array.isArray(a.retake_progress)
        ? a.retake_progress.filter(item => Number(item?.attempts_count) > 1)
        : [];
      const grid = element('div','analytics-grid');
      [[a.attempts_count ?? 0,'Сохранено попыток'],[`${Number(a.average_score ?? 0).toLocaleString('ru-RU')}%`,'Средний результат'],[retakes.length,'Показателей повторения']].forEach(([v,l])=>{const c=element('div','stat-card');c.append(element('strong','',v),element('span','',l));grid.append(c);}); root.append(grid);
      const topics = Array.isArray(a.topic_performance) ? a.topic_performance : [];
      const panel = element('div','analytics-panel'); panel.append(element('h3','','Результаты по темам'));
      if (!topics.length) panel.append(element('p','muted','Пока недостаточно данных для тематической аналитики. Пройдите один или несколько тестов.'));
      topics.forEach(t=>{const row=element('div','bar-row');row.append(element('span','',t.topic_name || t.topic_id || 'Тема'));const track=element('div','bar-track');const fill=document.createElement('i');fill.style.width=`${Math.max(0,Math.min(100,Number(t.score)||0))}%`;track.append(fill);row.append(track,element('strong','',`${Number(t.score||0).toLocaleString('ru-RU')}%`));panel.append(row);});root.append(panel);
      const weakest = Array.isArray(a.weakest_topics) ? a.weakest_topics : [];
      const weakPanel=element('div','analytics-panel');weakPanel.append(element('h3','','Темы для повторения'));
      weakPanel.append(element('p','muted',weakest.length ? weakest.map(x=>`${x.topic_id || 'Тема'} (${Number(x.score||0).toLocaleString('ru-RU')}%)`).join(' · ') : 'Нет данных о слабых темах.'));
      root.append(weakPanel);
      const history = Array.isArray(a.score_history) ? a.score_history : [];
      const historyPanel=element('div','analytics-panel');historyPanel.append(element('h3','','История прохождений'));
      if (!history.length) historyPanel.append(element('p','muted','Сохранённых попыток пока нет.'));
      history.slice().reverse().forEach(item=>{const row=element('div','bar-row');row.append(element('span','',item.quiz_title || item.quiz_id || 'Тест'));const track=element('div','bar-track');const fill=document.createElement('i');fill.style.width=`${Math.max(0,Math.min(100,Number(item.score)||0))}%`;track.append(fill);row.append(track,element('strong','',`${Number(item.score||0).toLocaleString('ru-RU')}%`));historyPanel.append(row);});
      root.append(historyPanel);
      const retakePanel=element('div','analytics-panel');retakePanel.append(element('h3','','Повторные попытки'));
      if (!retakes.length) retakePanel.append(element('p','muted','Для сравнения прогресса нужно пройти тест повторно.'));
      retakes.forEach(item=>retakePanel.append(element('p','review-line',`${item.quiz_title || item.quiz_id}: первый результат ${Number(item.first_score||0).toLocaleString('ru-RU')}%, последний ${Number(item.latest_score||0).toLocaleString('ru-RU')}%, изменение ${Number(item.score_change||0)>0?'+':''}${Number(item.score_change||0).toLocaleString('ru-RU')} п.п.`)));
      root.append(retakePanel);
    } catch(error) { root.replaceChildren(element('div','loading-card',error.message)); showNotice(error.message); }
  }
  $('refresh-quizzes').addEventListener('click',loadQuizzes);
  $('back-to-list').addEventListener('click',()=>{history.replaceState(null,'','/');setView('home');});
  $('prev-btn').addEventListener('click',()=>{if(state.current>0){state.current--;renderQuestion();}});
  $('next-btn').addEventListener('click',()=>{if(state.current<state.quiz.questions.length-1){state.current++;renderQuestion();}});
  $('submit-btn').addEventListener('click',submitQuiz);
  $('retake-btn').addEventListener('click',()=>openQuiz(state.quizId));
  $('results-home').addEventListener('click',()=>{history.replaceState(null,'','/');setView('home');});
  document.querySelectorAll('.nav-link').forEach(button=>button.addEventListener('click',()=>setView(button.dataset.view)));
  $('material-file').addEventListener('change',e=>{$('selected-file').textContent=e.target.files[0]?.name || 'Файл не выбран';});
  $('upload-form').addEventListener('submit',async e=>{
    e.preventDefault(); const file=$('material-file').files[0]; if(!file)return;
    const button=e.currentTarget.querySelector('button[type="submit"]');button.disabled=true;button.textContent='Извлекаем…';$('extract-result').classList.add('hidden');
    try { const form=new FormData();form.append('file',file);const data=await api('/materials/extract',{method:'POST',body:form});const extracted=data.extracted||{};const box=$('extract-result');box.replaceChildren(element('h3','','Текст успешно извлечён'),element('p','muted',`${extracted.source_document||file.name} · ${extracted.metadata?.character_count??(extracted.text||'').length} символов · разделов: ${extracted.metadata?.section_count??(extracted.sections||[]).length}`));box.append(element('pre','',extracted.text||'Извлечённый текст пуст.'));box.classList.remove('hidden');showNotice('Материал обработан Parser. Следующий этап Skills выполняется отдельно.','success'); }
    catch(error){showNotice(error.message);} finally{button.disabled=false;button.textContent='Извлечь текст';}
  });
  loadQuizzes();
})();
