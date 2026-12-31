// Her header, the same on every page the live monitor serves (web/livefeed.py
// puts this script at the top of each one): her logo opening every page, her
// name and mood, what she's doing in the middle, and Online opening what she's
// running on. Served by web/chat_web.py with the page list filled in.
// The chat page feeds it from its own updates (lunaHead.update); anywhere
// else it keeps itself up to date from /chat/state.
(() => {
  const NAV = __NAV__;
  // the colour theme (ui.theme, web/themes.py): every page's colours are mixes of
  // these tokens, with the purple ones as each page's own defaults
  const THEMES = __THEMES__;
  const APPROX = __APPROX__;          // the purple pages' one-off colours, as mixes for the other themes
  let theme = __THEME__;
  const themeCss = document.createElement('style');
  themeCss.id = 'luna-theme';
  document.head.appendChild(themeCss);
  // A browser without color-mix() (an old tablet's) can't read the pages' colours,
  // so there they're worked out here and written into the page's styles instead.
  const mixes = !(window.CSS && CSS.supports('color', 'color-mix(in srgb, red 50%, blue)'));
  const asWritten = new Map();                           // style element -> its text as written
  function flat(css, t) {
    const hex = h => { h = h.slice(1); if (h.length === 3) h = [...h].map(c => c + c).join('');
      return [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16)).concat(h.length === 8 ? parseInt(h.slice(6), 16) / 255 : 1); };
    const rgba = c => `rgba(${c.slice(0, 3).map(Math.round).join(',')},${+c[3].toFixed(3)})`;
    const col = s => s === 'transparent' ? [0, 0, 0, 0] : s[0] === '#' ? hex(s) : s.match(/[\d.]+/g).map(Number);
    css = css.replace(/var\(--t-([a-z0-9-]+)\)/g, (m, k) => t[k] || m);
    const one = /color-mix\(in srgb,\s*(#[0-9a-f]+|rgba\([^)]*\)|transparent)\s+(\d+)%,\s*(#[0-9a-f]+|rgba\([^)]*\)|transparent)\)/i;
    for (let m; (m = one.exec(css));) {           // innermost first: a mix of mixes comes out right
      const a = col(m[1]), b = col(m[3]), p = m[2] / 100, w = a[3] * p + b[3] * (1 - p);
      const c = [0, 1, 2].map(i => w ? (a[i] * a[3] * p + b[i] * b[3] * (1 - p)) / w : 0).concat(w);
      css = css.slice(0, m.index) + rgba(c) + css.slice(m.index + m[0].length);
    }
    return css;
  }
  function flatten(t) {
    // the one-off colours too: as themselves in purple, as their mix otherwise
    t = {...t};
    for (const [h, e] of Object.entries(APPROX)) t['c-' + h] = theme === 'purple' ? '#' + h : flat(e, t);
    for (const el of document.querySelectorAll('style')) {
      if (el === themeCss) continue;
      if (!asWritten.has(el)) asWritten.set(el, el.textContent);
      if (/--t-|color-mix/.test(asWritten.get(el))) el.textContent = flat(asWritten.get(el), t);
    }
  }
  function setTheme(name) {
    theme = THEMES[name] ? name : 'purple';
    const t = THEMES[theme];
    const near = theme === 'purple' ? '' : Object.entries(APPROX)       // purple keeps them exact
      .map(([h, e]) => `--t-c-${h}:${mixes ? flat(e, t) : e};`).join('');
    themeCss.textContent = 'html:root{' + Object.entries(t).filter(([k]) => k !== 'label')
      .map(([k, v]) => `--t-${k}:${v};`).join('') + near + `color-scheme:${theme === 'light' ? 'light' : 'dark'}}`;
    if (mixes) flatten(t);
    const bar = document.querySelector('meta[name=theme-color]');     // the phone's browser bar
    if (bar) bar.content = t.bg;
    const pick = document.querySelector('#luna-head .lh-theme select');
    if (pick) pick.value = theme;
  }
  setTheme(theme);
  const here = location.pathname;
  const css = `
:root{--t-c-2a2040:#2a2040;--t-c-2c2640:#2c2640;--t-c-3a2d55:#3a2d55;--t-c-5d5378:#5d5378;--t-c-6b6290:#6b6290;--t-c-7be0a8:#7be0a8;--t-c-7f8fb8:#7f8fb8;--t-c-a49bc0:#a49bc0;--t-c-e57ab8:#e57ab8;--t-c-ff87d7:#ff87d7;--t-c-ff8fa3:#ff8fa3;}
#luna-head,#luna-head *{box-sizing:border-box}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-track,::-webkit-scrollbar-corner{background:transparent}
::-webkit-scrollbar-thumb{background:color-mix(in srgb,var(--t-accent) 35%,transparent);background-clip:padding-box;border:3px solid transparent;border-radius:10px}
::-webkit-scrollbar-thumb:hover{background-color:color-mix(in srgb,var(--t-accent) 65%,transparent)}
::-webkit-scrollbar-button{display:none}
@supports not selector(::-webkit-scrollbar){*{scrollbar-width:thin;scrollbar-color:color-mix(in srgb,var(--t-accent) 40%,transparent) transparent}}
#luna-head{flex:none;position:relative;z-index:50;border-bottom:1px solid var(--t-c-3a2d55);background:color-mix(in srgb,var(--t-accent2) 11%,var(--t-bg));color:color-mix(in srgb,var(--t-accent2) 15%,var(--t-hi));
font:16px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;text-align:left}
#luna-head button{all:unset;box-sizing:border-box;cursor:pointer}
#luna-head .lh-top{max-width:860px;margin:0 auto;display:grid;grid-template-columns:1fr auto 1fr;align-items:center;gap:12px;
padding:10px 16px;position:relative}
#luna-head .lh-id{display:flex;align-items:center;gap:12px;min-width:0}
#luna-head .lh-name{color:var(--t-c-ff87d7);font-size:19px;font-weight:700}
#luna-head .lh-logo{flex:none;width:44px;height:44px;border-radius:50%;background:#fff;box-shadow:0 0 0 2px transparent;transition:box-shadow .15s}
#luna-head .lh-logo img{width:100%;height:100%;display:block;border-radius:50%}
#luna-head .lh-logo:hover,#luna-head .lh-logo[aria-expanded=true]{box-shadow:0 0 0 2px var(--t-c-ff87d7)}
#luna-head .lh-mood{color:var(--t-c-a49bc0);font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
#luna-head .lh-mood b{color:var(--t-c-ff87d7);font-weight:500}
#luna-head .lh-status{justify-self:center;color:color-mix(in srgb,var(--t-accent2) 15%,var(--t-hi));font-size:12.5px;background:var(--t-c-2a2040);border:1px solid var(--t-c-3a2d55);border-radius:999px;
padding:2px 10px;white-space:nowrap;text-decoration:none}
#luna-head .lh-status:empty{visibility:hidden}
#luna-head a.lh-status:hover{border-color:var(--t-c-ff87d7)}
#luna-head .lh-online{justify-self:end;display:flex;align-items:center;gap:7px;border:1px solid transparent;border-radius:999px;
padding:4px 11px;font-size:13px}
#luna-head .lh-online:hover,#luna-head .lh-online[aria-expanded=true]{background:var(--t-c-2a2040);border-color:var(--t-c-3a2d55)}
#luna-head .lh-online i{width:9px;height:9px;border-radius:50%;background:var(--t-c-7be0a8);box-shadow:0 0 6px var(--t-c-7be0a8)}
#luna-head.away .lh-online i{background:var(--t-c-ff8fa3);box-shadow:0 0 6px var(--t-c-ff8fa3)}
#luna-head .lh-drop{position:absolute;top:58px;z-index:60;background:color-mix(in srgb,var(--t-accent2) 11%,var(--t-bg));border:1px solid var(--t-c-3a2d55);border-radius:14px;
box-shadow:0 12px 32px #0009;display:none;max-width:min(440px,calc(100vw - 32px));max-height:calc(100vh - 80px);overflow-y:auto}
#luna-head .lh-drop.on{display:block}
#luna-head .lh-pages{left:16px;min-width:250px;padding:6px 0}
#luna-head .lh-pages .lh-h{padding:8px 18px 10px;border-bottom:1px solid var(--t-c-3a2d55);margin-bottom:6px;color:var(--t-c-ff87d7);font-size:18px;font-weight:700}
#luna-head .lh-pages a,#luna-head .lh-pages button{display:flex;align-items:center;gap:14px;width:100%;padding:10px 18px;color:color-mix(in srgb,var(--t-accent2) 15%,var(--t-hi));
text-decoration:none;font-size:15px}
#luna-head .lh-pages a:hover,#luna-head .lh-pages button:hover{background:var(--t-c-2a2040)}
#luna-head .lh-pages hr{border:0;border-top:1px solid var(--t-c-3a2d55);margin:6px 0;height:0}
#luna-head .lh-pages svg{width:20px;height:20px;flex:none;fill:none;stroke:var(--t-c-a49bc0);stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
#luna-head .lh-pages .on{color:var(--t-c-ff87d7)}#luna-head .lh-pages .on svg{stroke:var(--t-c-ff87d7)}
#luna-head .lh-info{right:16px;min-width:260px;padding:12px 18px}
#luna-head .lh-info table{border-collapse:collapse;font-size:13px;width:100%}
/* the theme picker under Online, taken out: the theme is set on the settings page (Theme)
#luna-head .lh-theme{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-top:10px;padding-top:10px;
  border-top:1px solid color-mix(in srgb,var(--t-accent) 22%,var(--t-bg));font-size:13px;color:color-mix(in srgb,var(--t-text) 68%,var(--t-bg))}
#luna-head .lh-theme select{all:revert;font:inherit;font-size:13px;padding:3px 6px;border-radius:6px;cursor:pointer;
  background:color-mix(in srgb,var(--t-accent) 8%,var(--t-bg));color:var(--t-text);border:1px solid color-mix(in srgb,var(--t-accent) 30%,var(--t-bg))}
*/
#luna-head .lh-info td{padding:2px 0;vertical-align:top;border:0;background:none}
#luna-head .lh-info td:first-child{color:var(--t-c-a49bc0);padding-right:14px;white-space:nowrap}
#luna-head .lh-info td:last-child{overflow-wrap:anywhere}
#luna-head .lh-meter{display:inline-block;position:relative;width:90px;height:7px;border-radius:4px;background:var(--t-c-2c2640);vertical-align:middle;overflow:hidden}
#luna-head .lh-meter::after{content:"";position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--t-c-6b6290)}
#luna-head .lh-meter i{position:absolute;top:0;bottom:0;background:var(--t-c-e57ab8);border-radius:4px}
#luna-head .lh-meter i.neg{background:var(--t-c-7f8fb8)}
#luna-ctx{position:fixed;z-index:9999;min-width:180px;background:color-mix(in srgb,var(--t-accent2) 11%,var(--t-bg));border:1px solid var(--t-c-3a2d55);border-radius:10px;
box-shadow:0 10px 28px #0009;padding:5px 0;font:14px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif;display:none}
#luna-ctx.on{display:block}
#luna-ctx button{all:unset;box-sizing:border-box;display:flex;justify-content:space-between;gap:24px;width:100%;padding:7px 14px;
color:color-mix(in srgb,var(--t-accent2) 15%,var(--t-hi));cursor:pointer}
#luna-ctx button:hover:not([disabled]){background:var(--t-c-2a2040)}
#luna-ctx button[disabled]{color:var(--t-c-5d5378);cursor:default}
#luna-ctx kbd{font:12px system-ui,sans-serif;color:var(--t-c-a49bc0)}
#luna-ctx .sp{font-weight:600;color:var(--t-hi)}
#luna-ctx hr{border:0;border-top:1px solid var(--t-c-3a2d55);margin:5px 0}
@media print{#luna-head,#luna-ctx{display:none}}`;
  const ICONS = {
    Chat: '<path d="M4 5h16v11H9l-5 4z"/>',
    Portrait: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1-4 4-6 8-6s7 2 8 6"/>',
    'Pose studio': '<path d="M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5 18 18M6 18l2.5-2.5M15.5 8.5 18 6"/>',
    Settings: '<path d="M18.8 9.8L21.3 10.0L21.3 14.0L18.8 14.2L18.4 15.3L20.0 17.1L17.1 20.0L15.3 18.4L14.2 18.8L14.0 21.3L10.0 21.3L9.8 18.8L8.7 18.4L6.9 20.0L4.0 17.1L5.6 15.3L5.2 14.2L2.7 14.0L2.7 10.0L5.2 9.8L5.6 8.7L4.0 6.9L6.9 4.0L8.7 5.6L9.8 5.2L10.0 2.7L14.0 2.7L14.2 5.2L15.3 5.6L17.1 4.0L20.0 6.9L18.4 8.7z"/><circle cx="12" cy="12" r="3"/>',
    'Live monitor': '<path d="M3 12h4l3-7 4 14 3-7h4"/>',
    Projects: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M8 13l2.5 2.5L16 10"/>',
    Network: '<circle cx="12" cy="5" r="2.2"/><circle cx="5" cy="18" r="2.2"/><circle cx="19" cy="18" r="2.2"/><path d="M12 7.2v4.3M12 11.5 6.5 16.3M12 11.5l5.5 4.8"/>',
    Connections: '<path d="M9 7V3M15 7V3M7 7h10v4a5 5 0 0 1-10 0zM12 16v5"/>',
    Thoughts: '<path d="M7 16a4 4 0 0 1-.5-8A5 5 0 0 1 16 6.5a4 4 0 0 1 1 9.5z"/><circle cx="8" cy="20" r="1.2"/>',
    Memory: '<path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z"/><path d="M5 17a3 3 0 0 1 3-3h11"/>',
    Exit: '<path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M10 16l-4-4 4-4M6 12h10"/>',
    Eval: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5.5 5.5"/>',
    Help: '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.7.3-1 .9-1 1.7M12 17h.01"/>',
  };
  const OTHER = '<circle cx="12" cy="12" r="8"/><path d="M12 8v8M8 12h8"/>';
  const onChat = here.startsWith('/chat/');

  const style = document.createElement('style');
  style.textContent = css;
  document.head.appendChild(style);
  if (mixes) flatten(THEMES[theme]);
  const head = document.createElement('div');
  head.id = 'luna-head';
  head.innerHTML = `<div class=lh-top>
    <div class=lh-id><button class=lh-logo title="Luna's pages" aria-haspopup=true aria-expanded=false><img src="/chat/logo.png" alt="Luna"></button>
    <span class=lh-name>Luna</span><span class=lh-mood title="current mood">mood: <b></b></span></div>
    <${onChat ? 'span' : 'a href="/chat/" title="to the chat"'} class=lh-status></${onChat ? 'span' : 'a'}>
    <button class=lh-online title="what Luna is running on" aria-haspopup=true aria-expanded=false><i></i><span>Online</span></button>
    <div class="lh-drop lh-pages" role=menu><div class=lh-h>Luna</div></div>
    <div class="lh-drop lh-info"><table></table><!-- <label class=lh-theme>Theme <select title="the colours of these pages"></select></label> --></div></div>`;
  const at = document.currentScript;      // right after <body>, so the header comes first
  if (at && at.parentNode === document.body) at.after(head); else document.body.prepend(head);
  // edge to edge and flush with the top, even on a page whose body has padding
  // or a max width (the memory page)
  function fit() {
    head.style.margin = head.style.width = '';
    const r = head.getBoundingClientRect(), page = document.documentElement.clientWidth;
    if (r.left || r.width !== page) { head.style.marginLeft = -r.left + 'px'; head.style.width = page + 'px'; }
    const top = r.top + scrollY;
    if (top) { head.style.marginTop = -top + 'px'; head.style.marginBottom = top + 'px'; }   // keep the page's own space under it
  }
  fit();
  addEventListener('resize', fit);
  const $ = s => head.querySelector(s);
  const pages = $('.lh-pages'), info = $('.lh-info'), logo = $('.lh-logo'), online = $('.lh-online');
  // the theme picker under Online, taken out: the theme is set on the settings page (Theme)
  // const pick = $('.lh-theme select');
  // for (const [name, t] of Object.entries(THEMES)) pick.append(new Option(t.label || name, name));
  // pick.value = theme;
  // pick.onchange = () => {
  //   setTheme(pick.value);
  //   fetch('/chat/theme', {method: 'POST', headers: {'Content-Type': 'application/json'},
  //                         body: JSON.stringify({name: pick.value})}).catch(() => {});
  // };

  // --- her pages ------------------------------------------------------------
  const say = text => fetch('/chat/say', {method: 'POST', headers: {'Content-Type': 'application/json'},
                                         body: JSON.stringify({text})}).catch(() => {});
  function item(label, el, on) {
    el.innerHTML = `<svg viewBox="0 0 24 24">${ICONS[label] || OTHER}</svg>`;
    el.append(label); el.setAttribute('role', 'menuitem');
    if (on) el.className = 'on';
    pages.appendChild(el);
    return el;
  }
  // three groups with a line between: her windows (chat, portrait, pose studio, live
  // monitor); her work and mind (projects, thoughts, memory, examples, a plugin's page);
  // setting her up (settings, connections, help). Then a line and Exit.
  const rule = () => pages.appendChild(document.createElement('hr'));
  const own = n => n[0] === 'Chat' || n[2];       // the ones with windows of their own
  const SETUP = ['Settings', 'Connections', 'Help'];
  const setup = n => SETUP.includes(n[0]);
  const groups = [NAV.filter(own), NAV.filter(n => !own(n) && !setup(n)),
                  SETUP.map(l => NAV.find(n => n[0] === l && !own(n))).filter(Boolean)].filter(g => g.length);
  const order = groups.flat();
  const ends = new Set(groups.slice(0, -1).map(g => g[g.length - 1][0]));
  for (const [label, href, command, title] of order) {
    if (command) {      // portrait, pose studio and the live monitor open windows of their own
      const b = item(label, document.createElement('button'));
      b.title = title || '';
      b.onclick = () => { say(command); open_(pages, false); };
    } else {
      const path = href.split('?')[0];
      item(label, Object.assign(document.createElement('a'), {href}), path === '/' ? here === '/' : here.startsWith(path));
    }
    if (ends.has(label)) rule();
  }
  rule();
  // Exit: /quit, the same as typing it (and her windows close with her)
  const exit = item('Exit', document.createElement('button'));
  exit.title = 'quit Luna';
  exit.onclick = ev => { ev.stopPropagation(); open_(pages, false); say('/quit'); };
  function open_(drop, on) {
    drop.classList.toggle('on', on);
    (drop === pages ? logo : online).setAttribute('aria-expanded', on);
  }
  logo.onclick = ev => { ev.stopPropagation(); open_(info, false); open_(pages, !pages.classList.contains('on')); };
  online.onclick = ev => { ev.stopPropagation(); open_(pages, false); open_(info, !info.classList.contains('on')); };
  addEventListener('click', ev => {
    if (!pages.contains(ev.target)) open_(pages, false);
    if (!info.contains(ev.target)) open_(info, false);
  });
  addEventListener('keydown', ev => { if (ev.key === 'Escape') { open_(pages, false); open_(info, false); } });

  // --- what she's doing -----------------------------------------------------
  function update(s) {
    if (s.theme && s.theme !== theme) setTheme(s.theme);     // changed on another page or in /set
    const name = s.name || 'Luna';
    $('.lh-name').textContent = $('.lh-h').textContent = name;
    $('.lh-status').textContent = s.status && s.status !== 'Idle' ? s.status : '';
    $('.lh-mood b').textContent = s.mood || '';
    $('.lh-mood').style.visibility = s.mood ? '' : 'hidden';
    $('.lh-info table').replaceChildren(...(s.rows || []).map(([k, val]) => {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      const m = k === 'Arousal' && /^(.*) \(([+-][\d.]+)\)$/.exec(String(val));
      if (m) {
        // "aroused (+0.50)": a meter from -1 to +1, filled from the middle,
        // pink above zero, grey-blue below
        const v = Math.max(-1, Math.min(1, Number(m[2]) || 0));
        const bar = document.createElement('span'), fill = document.createElement('i');
        bar.className = 'lh-meter';
        fill.style.left = (v < 0 ? 50 + v * 50 : 50) + '%';
        fill.style.width = Math.abs(v) * 50 + '%';
        fill.className = v < 0 ? 'neg' : '';
        bar.append(fill);
        td.append(bar, Object.assign(document.createElement('span'), {textContent: ' ' + m[1]}));
      } else td.textContent = val;
      tr.append(Object.assign(document.createElement('td'), {textContent: k}), td);
      return tr;
    }));
  }
  function reachable(yes) {
    head.classList.toggle('away', !yes);
    $('.lh-online span').textContent = yes ? 'Online' : 'Offline';
  }
  window.lunaHead = {update, reachable, setTheme, fed: false};

  // --- right click, in her colours -------------------------------------------
  // Copy, select all; in a text box cut, copy, paste and, on a misspelt word,
  // its spellings (core/spelling.py: the browser's own suggestions can't be
  // read by a page, and its menu brings Back, Reload and Inspect along).
  // Shift + right click still gives the browser's own menu.
  const ctx = document.createElement('div');
  ctx.id = 'luna-ctx';
  const mac = /Mac/.test(navigator.platform);
  const key = k => (mac ? '⌘' : 'Ctrl+') + k;
  ctx.innerHTML = `<div class=fix></div><button data-do=link>Copy link</button>
    <button data-do=cut>Cut<kbd>${key('X')}</kbd></button><button data-do=copy>Copy<kbd>${key('C')}</kbd></button>
    <button data-do=paste>Paste<kbd>${key('V')}</kbd></button>
    <button data-do=all>Select all<kbd>${key('A')}</kbd></button>`;
  // last in the body, once the page is all there (now, the body is only this script and the header)
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', () => document.body.appendChild(ctx));
  else document.body.appendChild(ctx);
  let field = null, link = null, word = null;   // the text box, link and misspelt word right-clicked, if any
  const editable = el => el && (el.isContentEditable ||
    (el.tagName === 'TEXTAREA') || (el.tagName === 'INPUT' && /^(text|search|url|tel|email)$/i.test(el.type)));
  const typed = f => f && !f.isContentEditable;   // a textarea or input: its text is .value
  const picked = () => typed(field) ? field.value.slice(field.selectionStart, field.selectionEnd) : String(getSelection());
  const hide = () => ctx.classList.remove('on');
  const esc = t => String(t).replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'})[c]);

  // Where in the box the click was: Firefox says exactly; elsewhere the
  // caret, which a right click moves there (unless it's inside a selection).
  function clickedAt(f, ev) {
    try {
      const p = document.caretPositionFromPoint && document.caretPositionFromPoint(ev.clientX, ev.clientY);
      if (p && p.offsetNode === f) return p.offset;
    } catch (e) {}
    return f.selectionStart;
  }
  // the word under the click in a text box: {start, end, text}, or null
  function wordAt(f, at) {
    const v = f.value;
    let a = at, b = at;
    while (a > 0 && /[A-Za-z']/.test(v[a - 1])) a--;
    while (b < v.length && /[A-Za-z']/.test(v[b])) b++;
    while (a < b && v[a] === "'") a++;
    while (b > a && v[b - 1] === "'") b--;
    return b - a >= 2 ? {start: a, end: b, text: v.slice(a, b)} : null;
  }
  // What each word typed into a box is known to be, asked as you type (a
  // moment after you stop), so a right click finds the answer already here
  // and the menu opens whole: before, it opened, then its spellings popped
  // in a moment later.
  const spelt = new Map();                  // word -> {known, suggestions}
  const WORDS = /[A-Za-z][A-Za-z']*[A-Za-z]/g;
  async function learn(words) {
    const want = [...new Set(words)].filter(w => !spelt.has(w)).slice(-40);
    if (!want.length) return;
    const r = await fetch('/chat/spell?' + want.map(w => 'w=' + encodeURIComponent(w)).join('&'), {cache: 'no-store'});
    const out = await r.json();
    for (const [w, v] of Object.entries(out)) spelt.set(w, v);
    if (spelt.size > 3000) for (const k of [...spelt.keys()].slice(0, 1000)) spelt.delete(k);
  }
  let typing = 0;
  addEventListener('input', ev => {
    const f = ev.target;
    if (!editable(f) || !typed(f)) return;
    clearTimeout(typing);
    typing = setTimeout(() => learn(f.value.match(WORDS) || []).catch(() => {}), 350);
  }, true);
  // the answer for one word: known now, or asked for and waited on a moment
  async function spelling(text) {
    if (!spelt.has(text)) {
      try {
        await Promise.race([learn([text]), new Promise(res => setTimeout(res, 300))]);
      } catch (e) {}
    }
    return spelt.get(text);
  }

  let opening = 0;
  function place(ev) {
    const w = ctx.offsetWidth, h = ctx.offsetHeight;
    ctx.style.left = Math.min(ev.clientX, innerWidth - w - 4) + 'px';
    ctx.style.top = Math.min(ev.clientY, innerHeight - h - 4) + 'px';
  }
  addEventListener('contextmenu', async ev => {
    if (ev.shiftKey) return;
    ev.preventDefault();
    field = editable(ev.target) ? ev.target : null;
    link = ev.target.closest && ev.target.closest('a[href]');
    word = null;
    const open = !!field && !field.readOnly && !field.disabled;
    hide();
    // a misspelt word: its spellings go at the top, and the menu opens once
    // it knows (at once when typing already asked; at most 300 ms otherwise,
    // and then without them rather than having them pop in afterwards)
    const w = open && typed(field) && field.selectionStart === field.selectionEnd ? wordAt(field, clickedAt(field, ev)) : null;
    const mine = ++opening;
    const out = w ? await spelling(w.text) : null;
    if (mine !== opening) return;                // right-clicked again meanwhile: that one opens
    const wrong = out && !out.known;
    word = wrong ? w : null;
    ctx.querySelector('.fix').innerHTML = !wrong ? '' : (out.suggestions.length
      ? out.suggestions.map(s => `<button class=sp data-do=fix data-w="${esc(s)}">${esc(s)}</button>`).join('')
      : '<button disabled>No suggestions</button>') + '<hr>';
    ctx.querySelector('[data-do=link]').style.display = link ? '' : 'none';
    for (const d of ['cut', 'paste']) ctx.querySelector(`[data-do=${d}]`).style.display = field ? '' : 'none';
    ctx.querySelector('[data-do=cut]').disabled = !open || !picked();
    ctx.querySelector('[data-do=copy]').disabled = !picked();
    ctx.querySelector('[data-do=paste]').disabled = !open || !navigator.clipboard;
    ctx.classList.add('on');
    place(ev);
  });
  // a click elsewhere closes the menu, and one still waiting on its spellings
  // doesn't open after it
  addEventListener('mousedown', ev => { if (!ctx.contains(ev.target)) { hide(); if (ev.button !== 2) opening++; } }, true);
  addEventListener('keydown', ev => { if (ev.key === 'Escape') hide(); });
  addEventListener('blur', hide);
  addEventListener('scroll', hide, true);
  ctx.addEventListener('mousedown', ev => ev.preventDefault());   // keep the selection and the caret where they are
  // Typing into the box the way a keyboard would: Ctrl+Z still undoes it,
  // and the page hears an input (the chat box grows, Send lights up)
  function put(text, start, end) {
    field.focus();
    if (typed(field)) field.setSelectionRange(start ?? field.selectionStart, end ?? field.selectionEnd);
    if (!document.execCommand('insertText', false, text) && typed(field)) {
      field.setRangeText(text, field.selectionStart, field.selectionEnd, 'end');
      field.dispatchEvent(new Event('input', {bubbles: true}));
    }
  }
  ctx.addEventListener('click', async ev => {
    const b = ev.target.closest('button');
    if (!b || b.disabled) return;
    hide();
    const what = b.dataset.do;
    if (what === 'fix' && word) {
      put(b.dataset.w, word.start, word.end);
    } else if (what === 'copy' || what === 'link' || what === 'cut') {
      const text = what === 'link' ? link.href : picked();
      try { await navigator.clipboard.writeText(text); } catch (e) { field && field.focus(); document.execCommand('copy'); }
      if (what === 'cut') put('');
    } else if (what === 'paste') {
      let text = '';
      try { text = await navigator.clipboard.readText(); } catch (e) { return; }   // the browser said no
      put(text);
    } else if (field) {
      field.focus();
      field.isContentEditable ? document.execCommand('selectAll') : field.select();
    } else {
      // the page's own content, never her header: the conversation in the chat,
      // a page's main part, else everything after the header
      const area = document.querySelector('#list') || document.querySelector('main');
      const range = document.createRange();
      if (area) range.selectNodeContents(area);
      else { range.setStartAfter(head); range.setEndBefore(ctx); }      // the menu is last in the body
      getSelection().removeAllRanges();
      getSelection().addRange(range);
    }
  });

  // anywhere but the chat: keep up by itself, waiting for a change each time
  addEventListener('DOMContentLoaded', async () => {
    if (window.lunaHead.fed) return;
    let v = null;
    for (;;) {
      try {
        const r = await fetch('/chat/state?head=1' + (v === null ? '' : `&v=${v}`), {cache: 'no-store'});
        if (!r.ok) throw new Error(r.status);
        const s = await r.json();
        v = s.v; update(s); reachable(true);
      } catch (e) {
        reachable(false);
        await new Promise(res => setTimeout(res, 3000));
      }
    }
  });
})();
