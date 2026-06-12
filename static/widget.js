(function () {
  const script = document.currentScript;
  const dentistId = script.getAttribute('data-dentist-id');
  const baseUrl = script.src.replace('/static/widget.js', '');

  if (!dentistId) return;

  // ── styles ──────────────────────────────────────────────────────────────
  const css = `
    #dc-launcher {
      position: fixed; bottom: 24px; right: 24px; z-index: 9999;
      width: 56px; height: 56px; border-radius: 50%; border: none;
      background: var(--dc-color); color: #fff; font-size: 26px;
      cursor: pointer; box-shadow: 0 4px 12px rgba(0,0,0,0.25);
      display: flex; align-items: center; justify-content: center;
    }
    #dc-window {
      position: fixed; bottom: 92px; right: 24px; z-index: 9998;
      width: 360px; max-height: 540px; border-radius: 12px;
      background: #fff; box-shadow: 0 8px 32px rgba(0,0,0,0.18);
      display: flex; flex-direction: column; overflow: hidden;
      font-family: system-ui, sans-serif; font-size: 14px;
    }
    #dc-header {
      background: var(--dc-color); color: #fff;
      padding: 14px 16px; font-weight: 600; font-size: 15px;
    }
    #dc-messages {
      flex: 1; overflow-y: auto; padding: 12px;
      display: flex; flex-direction: column; gap: 8px;
    }
    .dc-msg { max-width: 80%; padding: 8px 12px; border-radius: 10px; line-height: 1.45; }
    .dc-msg.user { align-self: flex-end; background: var(--dc-color); color: #fff; border-bottom-right-radius: 2px; }
    .dc-msg.bot  { align-self: flex-start; background: #f1f3f5; color: #1a1a1a; border-bottom-left-radius: 2px; }
    .dc-sources {
      font-size: 11px; color: #6b7280; margin-top: 4px;
      padding: 4px 12px; align-self: flex-start;
    }
    .dc-sources span { font-weight: 600; }
    #dc-input-row { display: flex; border-top: 1px solid #e5e7eb; }
    #dc-input {
      flex: 1; border: none; outline: none; padding: 10px 12px;
      font-size: 14px; resize: none;
    }
    #dc-send {
      border: none; background: var(--dc-color); color: #fff;
      padding: 0 16px; cursor: pointer; font-size: 18px;
    }
  `;

  const style = document.createElement('style');
  style.textContent = css;
  document.head.appendChild(style);

  // ── DOM ─────────────────────────────────────────────────────────────────
  const launcher = document.createElement('button');
  launcher.id = 'dc-launcher';
  launcher.textContent = '💬';

  const win = document.createElement('div');
  win.id = 'dc-window';
  win.style.display = 'none';
  win.innerHTML = `
    <div id="dc-header">RAG Assistant</div>
    <div id="dc-messages"></div>
    <div id="dc-input-row">
      <textarea id="dc-input" rows="1" placeholder="Type a message…"></textarea>
      <button id="dc-send">➤</button>
    </div>
  `;

  document.body.appendChild(launcher);
  document.body.appendChild(win);

  const header   = win.querySelector('#dc-header');
  const messages = win.querySelector('#dc-messages');
  const input    = win.querySelector('#dc-input');
  const sendBtn  = win.querySelector('#dc-send');

  // ── config ───────────────────────────────────────────────────────────────
  let primaryColor = '#2563eb';
  let history = [];
  let apiKey = '';

  fetch(`${baseUrl}/api/widget-config/${dentistId}`)
    .then(r => r.json())
    .then(cfg => {
      apiKey = cfg.api_key || '';
      primaryColor = cfg.primary_color || primaryColor;
      document.documentElement.style.setProperty('--dc-color', primaryColor);
      header.textContent = cfg.bot_name || 'RAG Assistant';
      if (cfg.welcome_message) addMessage('bot', cfg.welcome_message);
    })
    .catch(() => {
      document.documentElement.style.setProperty('--dc-color', primaryColor);
    });

  // ── toggle ───────────────────────────────────────────────────────────────
  launcher.addEventListener('click', () => {
    win.style.display = win.style.display === 'none' ? 'flex' : 'none';
    if (win.style.display === 'flex') input.focus();
  });

  // ── helpers ──────────────────────────────────────────────────────────────
  function addMessage(role, text) {
    const el = document.createElement('div');
    el.className = `dc-msg ${role}`;
    el.textContent = text;
    messages.appendChild(el);
    messages.scrollTop = messages.scrollHeight;
    return el;
  }

  function addSources(names) {
    const el = document.createElement('div');
    el.className = 'dc-sources';
    el.innerHTML = `<span>Sources:</span> ${names.join(', ')}`;
    messages.appendChild(el);
    messages.scrollTop = messages.scrollHeight;
  }

  // ── send ─────────────────────────────────────────────────────────────────
  function send() {
    const text = input.value.trim();
    if (!text) return;

    addMessage('user', text);
    input.value = '';
    sendBtn.disabled = true;

    const botEl = addMessage('bot', '…');
    let accumulated = '';

    // send history BEFORE this message — backend appends the current message itself
    const historySnapshot = history.slice(-10);

    fetch(`${baseUrl}/api/chat/${dentistId}`, {
      method: 'POST',
      headers: { 
        'Content-Type': 'application/json',
        'X-API-Key': apiKey        
      },
      body: JSON.stringify({ message: text, history: historySnapshot })
    }).then(res => {
      if (res.status === 429) { botEl.textContent = 'Error: could not reach server.'; sendBtn.disabled = false; return; }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let eventType = 'message';

      function read() {
        reader.read().then(({ done, value }) => {
          if (done) { sendBtn.disabled = false; return; }

          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split('\n');
          buffer = lines.pop();

          for (const line of lines) {
            if (line.startsWith('event: ')) {
              eventType = line.slice(7).trim();
            } else if (line.startsWith('data: ')) {
              const data = line.slice(6);
              if (eventType === 'status') {
                botEl.textContent = data;
                botEl.style.color = '#9ca3af';
                eventType = 'message';
              } else if (eventType === 'sources') {
                try {
                  const { sources } = JSON.parse(data);
                  if (sources && sources.length) addSources(sources);
                } catch (_) {}
                eventType = 'message';
              } else if (data === '[DONE]') {
                botEl.style.color = '';
                history.push({ role: 'user', content: text });
                history.push({ role: 'assistant', content: accumulated });
                sendBtn.disabled = false;
              } else {
                accumulated += data;
                botEl.style.color = '';
                botEl.textContent = accumulated;
                messages.scrollTop = messages.scrollHeight;
              }
            } else if (line === '') {
              eventType = 'message';
            }
          }
          read();
        }).catch(() => { botEl.textContent = 'Connection lost.'; sendBtn.disabled = false; });
      }
      read();
    }).catch(() => { botEl.textContent = 'Failed to connect.'; sendBtn.disabled = false; });
  }

  sendBtn.addEventListener('click', send);
  input.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); }
  });
})();
