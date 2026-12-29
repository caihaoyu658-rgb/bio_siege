// 统一的线性菜单图标，保持键盘焦点和可读标签在按钮本身。
const paths: Record<string, string> = {
  timer:'M9 2h6m-3 0v3m6 2 2-2M12 5a8.5 8.5 0 1 0 0 17 8.5 8.5 0 1 0 0-17zm0 4v5l3 2',
  store:'M3 9 5 3h14l2 6v2a3 3 0 0 1-6 0 3 3 0 0 1-6 0 3 3 0 0 1-6 0zM5 14v7h14v-7M10 21v-4h4v4',
  gem:'M3 9 8 3h8l5 6-9 12zM3 9h18M8 3l4 6 4-6M12 9v12',
  duel:'M12 2v5m0 10v5M2 12h5m10 0h5M3.5 12a8.5 8.5 0 1 0 17 0 8.5 8.5 0 1 0-17 0M11 12h2',
  home:'M3 10 12 3l9 7v11h-6v-7H9v7H3z',
  armory:'M2 8h7l2-2h5v2h4v4h-5l2 5-3 1-2-6H8l-3 4H2zm18 2h3M8 8v4',
  skull:'M8 21v-3l-4-2v-5a8 8 0 1 1 16 0v5l-4 2v3zM8 10l2 2H8zm8 0-2 2h2zm-4 5v1m0 3v2',
  book:'M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15',
  edit:'M4 16 16 4l4 4L8 20l-5 1zM14 6l4 4',
  volume:'M3 9h4l5-5v16l-5-5H3zM16 8q4 4 0 8m3-11q7 7 0 14',
  silent:'M3 9h4l5-5v16l-5-5H3zM16 9l6 6m0-6-6 6',
  gear:'M9 5l1-3h4l1 3 2 1 3-.6 2 3.5-2.2 2v2.4l2.2 2-2 3.5-3-.7-2 1-1 3h-4l-1-3-2-1-3 .7-2-3.5 2.2-2v-2.4L2 9l2-3.5L7 6zM15.6 12a3.6 3.6 0 1 1-7.2 0 3.6 3.6 0 1 1 7.2 0',
  play:'M5 2v20l16-10z',
  bot:'M5 7h14l2 3v8l-2 2H5l-2-2v-8zM12 7V3m-1 0h2M8 12v2m8-2v2M1 12v3m22-3v3m-13 2h4',
  create:'M10 12a4.5 4.5 0 1 0 0-9 4.5 4.5 0 1 0 0 9ZM2 21a8 7 0 0 1 14-5M20 10v9m-4-4.5h8',
  join:'M11 4h10v16H11M2 12h13m-5-5 5 5-5 5',
  map:'M2 6l7-3 6 3 7-3v15l-7 3-6-3-7 3zM9 3v15m6-12v15',
  left:'M15 5l-7 7 7 7', right:'M9 5l7 7-7 7', close:'M5 5l14 14M19 5 5 19',
  copy:'M9 9h12v12H9zM15 6V3H3v12h3',
  window:'M10 5H3v16h16v-7M13 3h8v8m0-8L10 14',
  expand:'M9 3H3v6m12-6h6v6m-6 12h6v-6M9 21H3v-6',
  keyboard:'M2 5h20v14H2zM5 9h.1M9 9h.1M13 9h.1M17 9h.1M6 12h.1M10 12h.1M14 12h.1M18 12h.1M8 15h8',
  signal:'M3 20v-3m5 3v-8m5 8V8m5 12V3',
  rotate:'M8 5 3 9l5 4M3 9h10c11 0 11 10 0 10H8',
  check:'M4 12l5 5L20 6',
}
export function icon(name: string): string {
  return `<svg viewBox="0 0 24 24" stroke="currentColor" stroke-width="${name==='signal'?3:1.8}" stroke-linejoin="round" stroke-linecap="round" fill="${name==='play'?'currentColor':'none'}" aria-hidden="true"><path d="${paths[name]}"/></svg>`
}
