'use strict';
const $ = id => document.getElementById(id);
const statusText = text => { $('status').textContent = text; };
const speech = window.speechSynthesis;
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
let messages = [];
let busy = false;
let recording = null;

function controls(working) {
  busy = working;
  for (const id of ['model', 'refresh', 'clear', 'pull', 'catalog', 'prompt', 'lang']) {
    $(id).disabled = working || !!recording;
  }
  $('send').disabled = working || !!recording || !$('model').value;
  $('listen').disabled = working || !!recording || !messages.length;
  $('mic').disabled = working;
  $('pull').disabled ||= !$('catalog').value;
}

async function api(route, data) {
  const response = await fetch('/local-voice/' + route, data ? {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)
  } : {});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Local service unavailable');
  return result;
}

function reset() {
  speech?.cancel();
  messages = [];
  $('thread').replaceChildren();
  $('prompt').value = '';
  controls(false);
  statusText('Conversation cleared.');
}

async function refresh(preferred = $('model').value) {
  controls(true);
  statusText('Connecting to Ollama…');
  try {
    const {models, catalog} = await api('models');
    $('model').replaceChildren(...models.map(name => new Option(name, name)));
    $('catalog').replaceChildren(...catalog.filter(name => !models.includes(name)).map(name => new Option(name, name)));
    if (models.includes(preferred)) $('model').value = preferred;
    if ($('model').value !== preferred && messages.length) reset();
    statusText(models.length ? 'Ready on this device.' : 'Install a model to start chatting.');
  } catch (error) {
    $('model').replaceChildren();
    statusText(error.message);
  } finally {
    controls(false);
  }
}

$('refresh').onclick = () => refresh();
$('model').onchange = reset;
$('clear').onclick = reset;
$('pull').onclick = async () => {
  const model = $('catalog').value;
  if (!model || !confirm('Download ' + model + ' with Ollama? This may use several GB of data.')) return;
  controls(true);
  statusText('Downloading ' + model + '…');
  try {
    await api('pull', {model});
    if (messages.length) reset();
    await refresh(model);
  } catch (error) {
    statusText(error.message);
  } finally {
    controls(false);
  }
};

function append(turn) {
  messages.push(turn);
  const bubble = document.createElement('article');
  bubble.className = turn.role;
  bubble.textContent = turn.content;
  $('thread').append(bubble);
  $('thread').scrollTop = $('thread').scrollHeight;
}

document.querySelector('form').onsubmit = async e => {
  e.preventDefault();
  const content = $('prompt').value.trim();
  if (!content || busy || recording || !$('model').value) return;
  controls(true);
  speech?.cancel();
  statusText('Thinking locally…');
  try {
    const question = {role: 'user', content};
    const {reply} = await api('chat', {model: $('model').value, messages: [...messages.slice(-10), question]});
    append(question);
    append({role: 'assistant', content: reply});
    $('prompt').value = '';
    statusText('Reply ready.');
  } catch (error) {
    statusText(error.message);
  } finally {
    controls(false);
    $('prompt').focus();
  }
};

$('mic').onclick = () => {
  if (recording) return recording.stop();
  if (!Recognition || !('processLocally' in Recognition.prototype)) {
    return statusText('On-device dictation is unavailable in this browser. Type your message instead.');
  }
  speech?.cancel();
  const rec = new Recognition();
  rec.lang = $('lang').value;
  rec.processLocally = true;
  rec.onresult = event => {
    $('prompt').value = ($('prompt').value + ' ' + event.results[0][0].transcript).trim().slice(0, 8000);
    statusText('Review your transcript before sending.');
  };
  rec.onerror = event => statusText('Dictation unavailable (' + event.error + '). Check mic permissions and offline languages.');
  rec.onend = () => {
    recording = null;
    $('mic').textContent = 'Dictate';
    controls(false);
    if ($('status').textContent === 'Listening…') statusText('Dictation stopped.');
  };
  try {
    rec.start();
    recording = rec;
    controls(false);
    $('mic').textContent = 'Stop';
    statusText('Listening…');
  } catch {
    statusText('Could not start the microphone.');
  }
};

$('listen').onclick = () => {
  if (speech?.speaking) {
    speech.cancel();
    $('listen').textContent = 'Read aloud';
    return;
  }
  const lang = $('lang').value;
  const voices = speech?.getVoices().filter(v => v.localService) || [];
  const voice = voices.find(v => v.lang === lang) || voices.find(v => v.lang.split('-')[0] === lang.split('-')[0]);
  if (!voice) return statusText('Install a local voice for this language to read aloud.');
  const utterance = new SpeechSynthesisUtterance(messages.at(-1).content);
  utterance.voice = voice;
  utterance.lang = voice.lang;
  $('listen').textContent = 'Stop reading';
  utterance.onend = utterance.onerror = () => { $('listen').textContent = 'Read aloud'; };
  speech.speak(utterance);
};
refresh();
