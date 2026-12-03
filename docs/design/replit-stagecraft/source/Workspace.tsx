import './_group.css';
import { useEffect, useMemo, useRef, useState } from 'react';
import {
  ArrowRight, BookOpen, Check, ChevronRight, CircleHelp,
  Clock3, FileText, Home, Library, ListChecks, LogIn,
  Pencil, Plus, Printer, Search, ShieldCheck, Trash2, Users, X, Zap,
} from 'lucide-react';

type Role = 'director' | 'stage_manager' | 'actor' | 'crew';
type ScriptLine = { id: number; number: number; text: string };
type Scene = { id: number; title: string; location: string; lines: ScriptLine[] };
type Member = { id: number; name: string; email: string; role: Role };
type Cue = { id: number; type: string; label: string; instruction: string; sceneId: number; lineId: number };
type Production = { id: number; title: string; director: string; status: string; updated: string; scenes: Scene[]; members: Member[]; script: string; cues: Cue[] };
type Roster = { id: number; title: string; date: string; actors: string[]; attendance: Record<string, string> };
const ROLE_LABEL: Record<Role, string> = { director: 'Director', stage_manager: 'Stage manager', actor: 'Actor', crew: 'Crew' };
const roleCaps: Record<Role, string> = {
  director: 'Can invite members, edit scripts and create rehearsals. Attendance and cues are view only.',
  stage_manager: 'Can edit script, create rehearsals and manage attendance and cues.',
  actor: 'Can view the script breakdown and cue sheets for this production.',
  crew: 'Can view the script breakdown and cue sheets for this production.',
};
const seedScript = `A MIDSUMMER NIGHT'S DREAM\n\nACT I\n\nSCENE 1. ATHENS. THE DUKE'S PALACE.\n\nTHESEUS: Now, fair Hippolyta, our nuptial hour\nDraws on apace; four happy days bring in\nAnother moon: but, O, methinks, how slow\nThis old moon wanes! she lingers my desires.\n\nHIPPOLYTA: Four days will quickly steep themselves in night;\nFour nights will quickly dream away the time.\n\nSCENE 2. ATHENS. A ROOM IN QUINCE'S HOUSE.\n\nQUINCE: Is all our company here?\nBOTTOM: You were best to call them generally, man by man.\nQUINCE: Here is the scroll of every man's name, which is\nthought fit, through all Athens, to play in our interlude.\n\nACT II\n\nSCENE 3. A WOOD NEAR ATHENS.\n\nPUCK: How now, spirit! whither wander you?\nFAIRY: Over hill, over dale, through bush, through brier.\nPUCK: I do wander everywhere, swifter than the moon's sphere.`;
const sampleAccounts: Member[] = [
  { id: 11, name: 'Mara Ellison', email: 'mara.ellison@example.test', role: 'director' },
  { id: 12, name: 'Theo Park', email: 'theo.park@example.test', role: 'stage_manager' },
  { id: 13, name: 'Inez Cole', email: 'inez.cole@example.test', role: 'actor' },
  { id: 14, name: 'Caleb Wright', email: 'caleb.wright@example.test', role: 'actor' },
  { id: 15, name: 'June Alvarez', email: 'june.alvarez@example.test', role: 'crew' },
  { id: 16, name: 'Ravi Shah', email: 'ravi.shah@example.test', role: 'crew' },
  { id: 17, name: 'Lena Brooks', email: 'lena.brooks@example.test', role: 'actor' },
];
const glassScript = `THE GLASS MENAGERIE\n\nSCENE 1. THE WINGFIELD APARTMENT.\n\nTOM: The play is memory. Being a memory play, it is dimly lighted.\n\nSCENE 2. THE FIRE ESCAPE.\n\nAMANDA: Rise and shine, rise and shine!`;
const ourTownScript = `OUR TOWN\n\nACT I: DAILY LIFE\n\nSCENE 1. GROVER'S CORNERS.\n\nSTAGE MANAGER: This is the way we were in the beginning of things.\n\nACT II: LOVE AND MARRIAGE\n\nSCENE 2. THE CHURCH.\n\nGEORGE: I don't want to grow old.`;
const roleChoices: Role[] = ['director', 'stage_manager', 'actor', 'crew'];
function scenesForScript(script: string, existing: Scene[], sceneIds?: number[]): Scene[] | null {
  const rows = script.split(/\r?\n/);
  const starts = rows.map((text, index) => ({ text, index, match: text.match(/^\s*SCENE\s+(\d+)[.:]?\s*(.*?)\s*$/i) }))
    .filter((row): row is { text: string; index: number; match: RegExpMatchArray } => Boolean(row.match));
  if (!starts.length) return null;
  return starts.map((start, sceneIndex) => {
    const id = sceneIds?.[sceneIndex] ?? existing[sceneIndex]?.id ?? Date.now() + sceneIndex * 10000;
    const end = starts[sceneIndex + 1]?.index ?? rows.length;
    const startIndex = sceneIndex === 0 ? 0 : start.index;
    const title = (start.match[2] || `Scene ${start.match[1]}`).replace(/[.]+$/, '').trim();
    const lines = rows.slice(startIndex, end).map((text, index) => ({
      id: existing[sceneIndex]?.lines?.[index]?.id ?? id * 100 + index + 1,
      number: index + 1,
      text,
    }));
    return { id, title, location: `Act · Scene ${start.match[1]}`, lines };
  });
}
const midsummerScenes = scenesForScript(seedScript, [], [101, 102, 103]) ?? [];
const glassScenes = scenesForScript(glassScript, [], [201, 202]) ?? [];
const ourTownScenes = scenesForScript(ourTownScript, [], [301, 302]) ?? [];
const lineIdAt = (scene: Scene, number: number) => scene.lines.find(line => line.number === number)?.id ?? scene.lines[0]?.id ?? 1;
const defaultProductions: Production[] = [
  { id: 1, title: 'A Midsummer Night’s Dream', director: 'Mara Ellison', status: 'In rehearsal', updated: 'Updated today', scenes: midsummerScenes, members: [sampleAccounts[0], sampleAccounts[1], sampleAccounts[2], sampleAccounts[3], sampleAccounts[4]], script: seedScript, cues: [{ id: 201, type: 'Lighting', label: 'Moonlight enters', instruction: 'Cool wash rises as the fairies enter.', sceneId: 103, lineId: lineIdAt(midsummerScenes[2], 8) }, { id: 202, type: 'Sound', label: 'Owl call', instruction: 'A single call from upstage right, then fade.', sceneId: 103, lineId: lineIdAt(midsummerScenes[2], 10) }] },
  { id: 2, title: 'The Glass Menagerie', director: 'Mara Ellison', status: 'Table read', updated: 'Updated yesterday', scenes: glassScenes, members: [sampleAccounts[0], sampleAccounts[1], sampleAccounts[5]], script: glassScript, cues: [] },
  { id: 3, title: 'Our Town', director: 'Mara Ellison', status: 'In rehearsal', updated: 'Updated 3 days ago', scenes: ourTownScenes, members: [sampleAccounts[0], sampleAccounts[1], sampleAccounts[6]], script: ourTownScript, cues: [] },
];
const seedRosters: Record<number, Roster[]> = { 1: [{ id: 1, title: 'Act I · Blocking', date: '2026-04-22T18:30:00.000Z', actors: ['Inez Cole', 'Caleb Wright'], attendance: { 'Inez Cole': 'Present', 'Caleb Wright': 'Not recorded' } }], 2: [], 3: [] };
function load<T>(key: string, fallback: T): T {
  try { const saved = localStorage.getItem(key); return saved ? JSON.parse(saved) as T : fallback; } catch { return fallback; }
}
function initials(name: string) { return name.split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase(); }
function asDate(date: string) { const d = new Date(date); return Number.isNaN(d.valueOf()) ? date : d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }); }
function asUtcDateTime(date: string) { const d = new Date(date); return Number.isNaN(d.valueOf()) ? date : `${d.toLocaleString('en-US', { weekday: 'long', month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit', timeZone: 'UTC' })} UTC`; }

export function Workspace() {
  const [productions, setProductions] = useState<Production[]>(() => load('sc-productions-v2', defaultProductions));
  const [rosters, setRosters] = useState<Record<number, Roster[]>>(() => load('sc-rosters-v2', seedRosters));
  const [page, setPage] = useState('productions');
  const [selectedId, setSelectedId] = useState(1);
  const [role, setRole] = useState<Role>('director');
  const [query, setQuery] = useState('');
  const [modal, setModal] = useState('');
  const [toast, setToast] = useState('');
  const [formError, setFormError] = useState('');
  const [searchCue, setSearchCue] = useState('');
  const [filterScene, setFilterScene] = useState('all');
  const [cueEditId, setCueEditId] = useState<number | null>(null);
  const [deleteCueId, setDeleteCueId] = useState<number | null>(null);
  const [simState, setSimState] = useState<'idle'|'loading'|'ready'|'error'>('idle');
  const [simReviewed, setSimReviewed] = useState(false);
  const [scriptText, setScriptText] = useState('');
  const [attendanceDraft, setAttendanceDraft] = useState<Record<string, string>>({});
  const [storageError, setStorageError] = useState(false);
  const [cueSceneDraft, setCueSceneDraft] = useState<number | ''>('');
  const [cueLineDraft, setCueLineDraft] = useState<number | ''>('');
  const dialogRef = useRef<HTMLElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const production = productions.find(p => p.id === selectedId) ?? productions[0];
  const currentRosters = rosters[selectedId] ?? [];
  const isEditor = role === 'director' || role === 'stage_manager';
  const canInvite = role === 'director';
  const canRoster = isEditor;
  const canCueEdit = role === 'stage_manager';
  const canScriptEdit = isEditor;
  const filteredProductions = useMemo(() => productions.filter(p => p.title.toLowerCase().includes(query.toLowerCase())), [productions, query]);
  const filteredCues = production?.cues.filter(c => (filterScene === 'all' || String(c.sceneId) === filterScene) && `${c.label} ${c.instruction} ${c.type}`.toLowerCase().includes(searchCue.toLowerCase())) ?? [];

  useEffect(() => {
    try {
      localStorage.setItem('sc-productions-v2', JSON.stringify(productions));
      localStorage.setItem('sc-rosters-v2', JSON.stringify(rosters));
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
  }, [productions, rosters]);
  useEffect(() => {
    if (toast) {
      const t = window.setTimeout(() => setToast(''), 2900);
      return () => window.clearTimeout(t);
    }
    return undefined;
  }, [toast]);
  useEffect(() => {
    if (page === 'script' && production) setScriptText(production.script);
    if (page === 'breakdown') { setSimState(production?.scenes.length ? 'ready' : 'idle'); setSimReviewed(false); }
  }, [page, selectedId]);
  useEffect(() => {
    if (!modal && deleteCueId === null) return;
    previousFocusRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const frame = window.requestAnimationFrame(() => {
      const first = dialogRef.current?.querySelector<HTMLElement>('input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), [tabindex="0"]');
      first?.focus();
    });
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        setModal('');
        setDeleteCueId(null);
      } else if (event.key === 'Tab' && dialogRef.current) {
        const focusable = [...dialogRef.current.querySelectorAll<HTMLElement>('input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), [tabindex="0"]')];
        if (!focusable.length) return;
        const first = focusable[0], last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener('keydown', onKeyDown);
    return () => {
      window.cancelAnimationFrame(frame);
      document.removeEventListener('keydown', onKeyDown);
      previousFocusRef.current?.focus();
    };
  }, [modal, deleteCueId]);

  function go(next: string) { setPage(next); setModal(''); setFormError(''); setAttendanceDraft({}); window.scrollTo?.({ top: 0, behavior: 'smooth' }); }
  function changeRole(next: Role) { setRole(next); setAttendanceDraft({}); }
  function updateProduction(next: Production) { setProductions(prev => prev.map(p => p.id === next.id ? next : p)); }
  function saveProduction(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); const fd = new FormData(event.currentTarget); const title = String(fd.get('title') || '').trim(); const director = String(fd.get('director') || '').trim();
    if (!title) { setFormError('Add a production title to continue.'); return; }
    const id = Date.now(); const created: Production = { id, title, director: director || 'Mara Ellison', status: 'In preparation', updated: 'Created just now', scenes: [], members: [{ id: id + 1, name: director || 'Mara Ellison', email: 'you@example.test', role: 'director' }], script: '', cues: [] };
    setProductions(prev => [created, ...prev]); setSelectedId(id); changeRole('director'); setToast('Production created in this sample workspace.'); go('detail');
  }
  function submitInvite(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); const fd = new FormData(event.currentTarget); const email = String(fd.get('email') || '').trim().toLowerCase(); const selectedRole = String(fd.get('role') || 'actor') as Role;
    const account = sampleAccounts.find(a => a.email.toLowerCase() === email);
    if (!account) { setFormError('No existing sample account matches that email. Try an address from the directory below.'); return; }
    if (production.members.some(m => m.email.toLowerCase() === email)) { setFormError('This person is already part of the company. Their role has not changed.'); return; }
    const next = { ...production, members: [...production.members, { ...account, role: selectedRole }] }; updateProduction(next); setToast(`${account.name} joined as ${ROLE_LABEL[selectedRole]}. No email was sent.`); setModal('');
  }
  function saveScript() {
    if (production.cues.length) { setFormError('Script replacement is blocked while cues exist. Remove every cue first; cues retain stable scene and line references.'); return; }
    const scenes = scenesForScript(scriptText, production.scenes);
    if (!scenes) { setFormError('No SCENE headings were found. Add at least one heading such as “SCENE 1. THE WOOD.” The existing scene index was not changed.'); return; }
    updateProduction({ ...production, script: scriptText, scenes }); setFormError(''); setToast(`Script saved locally. ${scenes.length} scene${scenes.length === 1 ? '' : 's'} found.`); setSimState('idle');
  }
  function simulateBreakdown() {
    setSimState('loading'); setSimReviewed(false);
    window.setTimeout(() => { setSimState('ready'); setToast('Sample breakdown is ready to review.'); }, 850);
  }
  function saveRoster(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); const fd = new FormData(event.currentTarget); const title = String(fd.get('title') || '').trim(); const date = String(fd.get('date') || '');
    const actors = fd.getAll('actors').map(String);
    if (!title || !date) { setFormError('Add a rehearsal title and date to continue.'); return; }
    if (!actors.length) { setFormError('Call at least one actor for this rehearsal.'); return; }
    const utcDate = new Date(`${date}:00Z`);
    if (Number.isNaN(utcDate.valueOf())) { setFormError('Enter a valid date and time in UTC.'); return; }
    const next: Roster = { id: Date.now(), title, date: utcDate.toISOString(), actors, attendance: Object.fromEntries(actors.map(a => [a, 'Not recorded'])) };
    setRosters(prev => ({ ...prev, [selectedId]: [next, ...(prev[selectedId] ?? [])] })); setToast('Rehearsal roster saved locally.'); setModal('');
  }
  function saveAttendance(rosterId: number) {
    const roster = currentRosters.find(r => r.id === rosterId);
    const rosterUpdates = Object.fromEntries((roster?.actors ?? []).filter(actor => `${rosterId}:${actor}` in attendanceDraft).map(actor => [actor, attendanceDraft[`${rosterId}:${actor}`]]));
    setRosters(prev => ({ ...prev, [selectedId]: (prev[selectedId] ?? []).map(r => r.id === rosterId ? { ...r, attendance: { ...r.attendance, ...rosterUpdates } } : r) }));
    setAttendanceDraft({}); setToast('Attendance saved to this sample workspace.');
  }
  function saveCue(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); const fd = new FormData(event.currentTarget); const type = String(fd.get('type') || 'Lighting'); const label = String(fd.get('label') || '').trim(); const instruction = String(fd.get('instruction') || '').trim(); const sceneId = Number(fd.get('sceneId')); const lineId = Number(fd.get('lineId'));
    const scene = production.scenes.find(s => s.id === sceneId);
    if (!label || !instruction || !scene || !scene.lines.some(line => line.id === lineId)) { setFormError('Complete the cue details and select a line from the chosen scene.'); return; }
    const cue: Cue = { id: cueEditId ?? Date.now(), type, label, instruction, sceneId, lineId };
    updateProduction({ ...production, cues: cueEditId ? production.cues.map(c => c.id === cue.id ? cue : c) : [...production.cues, cue] });
    setModal(''); setCueEditId(null); setToast(cueEditId ? 'Cue updated.' : 'Cue added to the sheet.');
  }
  function deleteCue() { updateProduction({ ...production, cues: production.cues.filter(c => c.id !== deleteCueId) }); setDeleteCueId(null); setToast('Cue removed.'); }
  function sceneName(id: number) { return production.scenes.find(s => s.id === id)?.title ?? 'Scene reference'; }
  function lineForCue(sceneId: number, id: number) { return production.scenes.find(s => s.id === sceneId)?.lines.find(line => line.id === id); }
  function openCue(cue?: Cue) {
    setCueEditId(cue?.id ?? null);
    const sceneId = cue?.sceneId ?? production.scenes[0]?.id ?? '';
    setCueSceneDraft(sceneId);
    setCueLineDraft(cue?.lineId ?? production.scenes.find(s => s.id === sceneId)?.lines[0]?.id ?? '');
    setFormError('');
    setModal('cue');
  }
  const navItems = [
    { id: 'productions', label: 'My productions', icon: Library },
    { id: 'detail', label: 'Production overview', icon: BookOpen },
    { id: 'script', label: 'Script', icon: FileText },
    { id: 'breakdown', label: 'Breakdown', icon: ListChecks },
    { id: 'rehearsals', label: 'Rehearsals', icon: Clock3 },
    { id: 'cues', label: 'Cue sheets', icon: Zap },
  ];
  const goProduction = (id: number) => { setAttendanceDraft({}); setSelectedId(id); setPage('detail'); };

  return <div className="sc-workspace">
    <div className="sc-frame">
      <aside className="sc-sidebar">
        <button className="sc-brand" onClick={() => go('home')} aria-label="StageCraft home"><span className="sc-brand-mark"><BookOpen size={15}/></span><span><span className="sc-brand-name">StageCraft</span><span className="sc-brand-sub">production desk</span></span></button>
        <div className="sc-nav-label">Company desk</div>
        <nav className="sc-nav" aria-label="Workspace pages">{navItems.map(item => { const Icon = item.icon; return <button key={item.id} className={page === item.id ? 'active' : ''} onClick={() => go(item.id)}><Icon/><span>{item.label}</span></button>; })}</nav>
        <div className="sc-sidebar-bottom">
          <div className="sc-role-box"><label htmlFor="sc-role-select">Preview as · not permissions</label><select id="sc-role-select" value={role} onChange={e => changeRole(e.target.value as Role)}>{roleChoices.map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select><div className="sc-role-help">{roleCaps[role]}</div></div>
          <button className="sc-nav-signin" onClick={() => go('login')}><LogIn size={15}/>Sign-in preview</button>
          <div className="sc-sample-stamp"><strong>Design preview</strong><br/>Sample data · Not connected to live accounts</div>
        </div>
      </aside>
      <main className="sc-main">
        <header className="sc-topbar">
          <div className="sc-crumb">{page === 'home' || page === 'login' ? 'Welcome' : <><button className="inline-link" onClick={() => go('productions')}>My productions</button><span> / </span><strong>{page === 'productions' ? 'All productions' : production?.title ?? 'Production'}</strong></>}</div>
          <div className="sc-top-actions"><span className="sc-date">Wednesday, April 22</span><span className="sc-avatar">{role === 'director' ? 'ME' : role === 'stage_manager' ? 'TP' : role === 'actor' ? 'IC' : 'JW'}</span></div>
        </header>
        <div className="sc-mobile-head"><button className="sc-brand" onClick={() => go('home')}><span className="sc-brand-mark"><BookOpen size={15}/></span><span className="sc-brand-name">StageCraft</span></button><button className="sc-icon-btn" aria-label="Open home" onClick={() => go('home')}><Home/></button></div>
        <div className="sc-mobile-nav">{navItems.map(item => { const Icon = item.icon; return <button key={item.id} className={page === item.id ? 'active' : ''} onClick={() => go(item.id)}><Icon/>{item.label}</button>; })}<button onClick={() => go('login')}><LogIn/>Sign in</button></div>
        <div className="sc-role-mobile"><span>Preview role</span><select value={role} onChange={e => changeRole(e.target.value as Role)}>{roleChoices.map(r => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select><span>· Sample only</span></div>
        {storageError && <div className="sc-banner error" role="alert"><ShieldCheck/><span><strong>Local save unavailable.</strong> Your browser could not store this sample change. Check browser storage settings or available space; the page remains usable for this session.</span></div>}

        {page === 'home' && <section className="sc-home">
          <div><p className="sc-eyebrow">A shared space for the company</p><h1 className="sc-home-title">From first<br/>read to <em>final bow.</em></h1><p className="sc-home-copy">Keep the details of making theatre in one thoughtful place: script notes, rehearsal calls, company and cues, all close at hand when the room gets busy.</p><div className="sc-title-actions" style={{justifyContent:'flex-start',marginTop:24}}><button className="sc-btn sc-btn-primary" onClick={() => go('productions')}>Enter sample workspace <ArrowRight/></button><button className="sc-btn" onClick={() => go('login')}>Sign in options</button></div><div className="sc-auth-ornament"/></div>
          <div className="sc-home-card"><p className="sc-eyebrow">Tonight at the desk</p><h2 style={{font:'600 25px Playfair Display,serif',margin:'0 0 18px'}}>A Midsummer Night’s Dream</h2><div className="sc-home-stat"><span>Company members</span><strong>5</strong></div><div className="sc-home-stat"><span>Script scenes</span><strong>3</strong></div><div className="sc-home-stat"><span>Next call</span><strong>6:30 pm</strong></div><div className="sc-divider"/><button className="sc-btn sc-btn-quiet" onClick={() => goProduction(1)}>Open production <ChevronRight/></button></div>
        </section>}
        {page === 'login' && <section className="sc-auth">
          <div className="sc-auth-copy"><p className="sc-eyebrow">StageCraft · company desk</p><h1>The work before<br/>the curtain.</h1><p>Sign-in screens are shown for interface review only. No credentials are sent or stored, and Google sign-in is not connected in this prototype.</p><div className="sc-auth-ornament"/><button className="sc-inline-link" onClick={() => go('home')}>Back to StageCraft home</button></div>
          <div className="sc-auth-card"><h2>Welcome back</h2><p className="sc-panel-note" style={{margin:'0 0 18px'}}>Use the form to preview validation states.</p><form onSubmit={e => { e.preventDefault(); setFormError('Sign-in is not connected in this preview. Your password was not saved.'); }}><div className="sc-field"><label className="sc-label" htmlFor="login-email">Email address</label><input className="sc-input" id="login-email" type="email" required placeholder="you@theatre.org"/></div><div className="sc-field"><label className="sc-label" htmlFor="login-password">Password</label><input className="sc-input" id="login-password" type="password" required placeholder="Enter your password"/></div>{formError && <div className="sc-form-error" role="alert">{formError}</div>}<button className="sc-btn sc-btn-primary" type="submit">Preview sign-in validation <ArrowRight/></button></form><div className="sc-divider"/><button className="sc-btn" onClick={() => setToast('Google sign-in is not connected. No account or OAuth request was started.')}><span className="sc-google-mark">G</span>Continue with Google</button><div className="sc-login-foot">Google login availability varies by the live site. This preview never starts OAuth.</div><div className="sc-divider"/><button className="sc-btn sc-btn-quiet" onClick={() => go('productions')}>Enter sample workspace <ChevronRight/></button></div>
        </section>}
        {page === 'productions' && <div className="sc-content">
          <div className="sc-title-row"><div><p className="sc-eyebrow">The company desk</p><h1 className="sc-title">My productions</h1><p className="sc-subtitle">A clear view of what’s in the room, and what’s ready for the next call.</p></div><div className="sc-title-actions"><button className="sc-btn sc-btn-primary" onClick={() => {setFormError('');setModal('production');}}><Plus/>New production</button><button className="sc-btn sc-btn-quiet" onClick={() => go('home')}><Home/>Home</button></div></div>
          <div className="sc-banner"><ShieldCheck/><span><strong>Design preview · Sample data · Not connected to live accounts.</strong> Changes stay in this browser only.</span></div>
          <div className="sc-toolbar"><div className="sc-search"><Search/><input aria-label="Search productions" className="sc-input" placeholder="Search productions…" value={query} onChange={e => setQuery(e.target.value)}/></div><span className="sc-result-count">{filteredProductions.length} {filteredProductions.length === 1 ? 'production' : 'productions'}</span></div>
          {filteredProductions.length ? <div className="sc-production-grid">{filteredProductions.map((p, i) => <article className="sc-production-card" key={p.id} onClick={() => goProduction(p.id)} tabIndex={0} role="button" onKeyDown={e => {if(e.key === 'Enter') goProduction(p.id);}}><div className="sc-card-top"><span className="sc-status">{p.status}</span><span className="sc-card-mark">{String(i + 1).padStart(2, '0')}</span></div><h2 className="sc-card-title">{p.title}</h2><div className="sc-card-meta">Directed by {p.director}</div><div className="sc-card-footer"><span>{p.members.length} company members</span><span>{p.updated} <ChevronRight size={13}/></span></div></article>)}</div> : <div className="sc-empty"><span className="sc-empty-mark"><Search/></span><h3>No productions found</h3><p>Try another title, or clear your search to see the whole company desk.</p><button className="sc-btn" onClick={() => setQuery('')}>Clear search</button></div>}
        </div>}
        {page === 'detail' && production && <div className="sc-content">
          <div className="sc-title-row"><div><p className="sc-eyebrow">{production.status} · Production overview</p><h1 className="sc-title">{production.title}</h1><p className="sc-subtitle">A company working document. Every role sees what they need for the next step.</p></div><div className="sc-title-actions">{canInvite && <button className="sc-btn sc-btn-primary" onClick={() => {setFormError('');setModal('invite');}}><Users/>Add company member</button>}<button className="sc-btn" onClick={() => go('script')}><FileText/>Open script</button></div></div>
          <div className="sc-banner"><ShieldCheck/><span><strong>Preview role: {ROLE_LABEL[role]}.</strong> This selector only changes this mockup’s view; it does not edit live membership permissions.</span></div>
          <div className="sc-overview-grid">
            <section className="sc-panel"><div className="sc-panel-head"><div><h2>Script scenes</h2><div className="sc-panel-note">{production.scenes.length} scenes · stable references for cues</div></div><button className="sc-btn sc-btn-quiet" onClick={() => go('script')}>View script <ChevronRight/></button></div>
              {production.scenes.length ? <div className="sc-scenes">{production.scenes.map((s,i) => <div className="sc-scene" key={s.id}><span className="sc-scene-num">0{i+1}</span><div><strong>{s.title}</strong><small>{s.location}</small></div><span className="sc-line-count">{s.lines.length} lines</span></div>)}</div> : <div className="sc-empty"><span className="sc-empty-mark"><FileText/></span><h3>No script scenes yet</h3><p>Add a script to start the breakdown.</p><button className="sc-btn" onClick={() => go('script')}>Open script</button></div>}
            </section>
            <section className="sc-panel"><div className="sc-panel-head"><div><h2>The company</h2><div className="sc-panel-note">{production.members.length} members</div></div>{canInvite && <button className="sc-icon-btn" aria-label="Add company member" onClick={() => {setFormError('');setModal('invite');}}><Plus/></button>}</div>
              <div className="sc-member-list">{production.members.map(m => <div className="sc-member" key={m.id}><span className="sc-member-avatar">{initials(m.name)}</span><div style={{flex:1}}><div className="sc-member-name">{m.name}</div><div className="sc-member-role">{m.email}</div></div><span className="sc-tag">{ROLE_LABEL[m.role]}</span></div>)}</div>
              {!canInvite && <div className="sc-help" style={{marginTop:12}}>Only the director can add an existing account. Preview role does not change membership.</div>}
            </section>
          </div>
          <div className="sc-overview-grid" style={{marginTop:18}}>
            <section className="sc-panel"><div className="sc-panel-head"><div><h2>Up next</h2><div className="sc-panel-note">Rehearsal calls and notes</div></div><button className="sc-btn sc-btn-quiet" onClick={() => go('rehearsals')}>Rehearsals <ChevronRight/></button></div>{currentRosters.length ? <div className="sc-rehearsal-list">{currentRosters.slice(0,2).map(r => <div className="sc-rehearsal-card" key={r.id}><div className="sc-rehearsal-date">{asDate(r.date)}</div><div className="sc-rehearsal-main"><strong>{r.title}</strong><small>{r.actors.length} actors called · {asUtcDateTime(r.date)}</small></div></div>)}</div> : <p className="sc-panel-note">No rehearsal calls have been added yet.</p>}</section>
            <section className="sc-panel"><div className="sc-panel-head"><div><h2>Cue sheet</h2><div className="sc-panel-note">{production.cues.length} cues · scene and line linked</div></div><button className="sc-btn sc-btn-quiet" onClick={() => go('cues')}>Open cues <ChevronRight/></button></div><p className="sc-panel-note">Visible to all company members. Changes are reserved for the stage manager.</p></section>
          </div>
        </div>}
        {page === 'script' && production && <div className="sc-content">
          <div className="sc-title-row"><div><p className="sc-eyebrow">Production file · Script</p><h1 className="sc-title">Script & scenes</h1><p className="sc-subtitle">{production.title} · paste script text or use a local .txt file as a starting point.</p></div><div className="sc-title-actions"><button className="sc-btn" onClick={() => go('breakdown')}><ListChecks/>View breakdown</button></div></div>
          <div className="sc-banner"><BookOpen/><span>Directors and stage managers can update the script. Any company member can view the breakdown. Uploads stay on this device and only fill the text area.</span></div>
          <div className="sc-script-layout">
            <section className="sc-panel"><div className="sc-panel-head"><div><h2>Script text</h2><div className="sc-panel-note">{canScriptEdit ? 'Local sample editor' : 'Read only for this preview role'}</div></div><span className="sc-tag">{production.cues.length} cue references</span></div>
              <div className="sc-field"><label className="sc-label" htmlFor="sc-script-upload">Choose a local text file</label><input id="sc-script-upload" type="file" accept=".txt,text/plain" disabled={!canScriptEdit} className="sc-input" onChange={e => { const file=e.currentTarget.files?.[0]; if(file) {const reader=new FileReader(); reader.onload=()=>setScriptText(String(reader.result??''));reader.readAsText(file);setToast('Local text file loaded into the editor. Not uploaded.');} }}/><div className="sc-help">No file is sent to a server.</div></div>
              <textarea className="sc-textarea" aria-label="Script text" value={scriptText} readOnly={!canScriptEdit} onChange={e => setScriptText(e.target.value)} style={{minHeight:320,fontFamily:"'DM Mono',monospace",fontSize:11}}/>
              {!canScriptEdit && <div className="sc-help">Only directors and stage managers can edit script text.</div>}
              {formError && <div className="sc-form-error" role="alert" style={{marginTop:10}}>{formError}</div>}
              {canScriptEdit && <div className="sc-script-actions"><button className="sc-btn sc-btn-primary" onClick={saveScript}><Check/>Save script & split scenes</button><button className="sc-btn" onClick={() => setScriptText(production.script)}>Discard local edits</button></div>}
            </section>
            <section className="sc-panel"><div className="sc-panel-head"><div><h2>Scene index</h2><div className="sc-panel-note">Persistent references used by cue sheets</div></div></div>{production.scenes.length ? production.scenes.map((s,i)=><div className="sc-scene-ref" key={s.id}><div><strong>SCENE {String(i+1).padStart(2,'0')}</strong><br/><span>{s.title}</span></div><span>{s.lines.length} lines</span></div>) : <div className="sc-empty"><span className="sc-empty-mark"><FileText/></span><h3>Scene index is empty</h3><p>Paste a script with “SCENE 1” headings, then save to split it into scenes.</p></div>}
              <div className="sc-simulated"><strong>Reference integrity</strong><br/>Scene and line IDs are retained when cues exist. The production script cannot be replaced until every cue is removed.</div>
            </section>
          </div>
        </div>}
        {page === 'breakdown' && production && <div className="sc-content">
          <div className="sc-title-row"><div><p className="sc-eyebrow">Production file · Breakdown</p><h1 className="sc-title">Scene breakdown</h1><p className="sc-subtitle">A quick-read overview for the room. Available to everyone in the company.</p></div><div className="sc-title-actions">{isEditor && <button className="sc-btn sc-btn-primary" onClick={simulateBreakdown} disabled={simState==='loading'}><Zap/>{simState==='loading'?'Preparing sample…':'Run sample breakdown'}</button>}</div></div>
          <div className="sc-banner"><CircleHelp/><span><strong>Simulated sample result.</strong> This prototype does not send script text to an AI service. Review and retry controls demonstrate the intended flow only.</span></div>
          {simState === 'loading' ? <div className="sc-panel"><div className="sc-panel-note">Reading scenes and preparing a sample breakdown…</div><div style={{height:8,background:'#eee8df',borderRadius:5,marginTop:15}}/><div style={{height:8,width:'68%',background:'#eee8df',borderRadius:5,marginTop:9}}/></div> : simState === 'error' ? <div className="sc-empty"><h3>Breakdown needs another pass</h3><p>The sample result did not load.</p><button className="sc-btn" onClick={simulateBreakdown}>Retry sample</button></div> : simState === 'ready' ? <div className="sc-overview-grid"><section className="sc-panel"><div className="sc-panel-head"><div><h2>Room notes</h2><div className="sc-panel-note">Simulated observations · not a live AI response</div></div><span className="sc-tag">Sample</span></div>{production.scenes.map((s,i)=><div className="sc-scene-ref" key={s.id}><div><strong>{s.location}</strong><br/><span>{i===0?'Introduce the court and establish the pace of the opening exchange.':'Mark entrances, crossings and shifts in atmosphere for rehearsal.'}</span></div></div>)}<div className="sc-simulated">Suggested focus: entrances, playable objectives, and transitions between locations. Confirm every note in the room.</div><div className="sc-script-actions"><button className="sc-btn sc-btn-primary" onClick={() => {setSimReviewed(true);setToast('Breakdown marked reviewed for this session.');}}><Check/>{simReviewed?'Reviewed':'Mark reviewed'}</button><button className="sc-btn" onClick={simulateBreakdown}>Retry sample</button></div></section><section className="sc-panel"><h2>Scene references</h2><p className="sc-panel-note" style={{margin:'4px 0 14px'}}>Based on the current sample script</p>{production.scenes.map(s=><div className="sc-scene-ref" key={s.id}><div><strong>{s.location}</strong><br/><span>{s.title}</span></div><span>{s.lines.length} lines</span></div>)}</section></div> : <div className="sc-empty"><span className="sc-empty-mark"><ListChecks/></span><h3>No breakdown yet</h3><p>{isEditor?'Run a simulated sample breakdown to see a reviewable result.':'The director or stage manager can prepare a breakdown for the company.'}</p>{isEditor&&<button className="sc-btn sc-btn-primary" onClick={simulateBreakdown}><Zap/>Prepare sample breakdown</button>}</div>}
        </div>}
        {page === 'rehearsals' && production && <div className="sc-content">
          <div className="sc-title-row"><div><p className="sc-eyebrow">Production schedule</p><h1 className="sc-title">Rehearsals</h1><p className="sc-subtitle">Calls and attendance for {production.title}.</p></div><div className="sc-title-actions">{canRoster && <button className="sc-btn sc-btn-primary" onClick={() => {setFormError('');setModal('roster');}}><Plus/>Create rehearsal</button>}</div></div>
          {!canRoster && <div className="sc-banner error"><ShieldCheck/><span>Rehearsal lists are available to directors and stage managers only. Your preview role ({ROLE_LABEL[role]}) has no rehearsal access.</span></div>}
          {canRoster && <div className="sc-banner"><Clock3/><span>Directors and stage managers can create calls. Only the stage manager records attendance; the director has read-only access.</span></div>}
          {canRoster && <>{currentRosters.length ? <div className="sc-rehearsal-list">{currentRosters.map(r => <section className="sc-panel" key={r.id}><div className="sc-panel-head"><div className="sc-rehearsal-main"><strong>{r.title}</strong><small>{asUtcDateTime(r.date)} · {r.actors.length} called</small></div><span className="sc-tag">{role === 'stage_manager' ? 'Attendance editable' : 'Read only'}</span></div><div className="sc-table-wrap"><table className="sc-table"><thead><tr><th>Called actor</th><th>Attendance</th></tr></thead><tbody>{r.actors.map(actor=><tr key={actor}><td>{actor}</td><td>{role==='stage_manager' ? <select className="sc-select" style={{maxWidth:170,padding:'6px 8px'}} value={attendanceDraft[`${r.id}:${actor}`] ?? r.attendance[actor] ?? 'Not recorded'} onChange={e=>setAttendanceDraft(prev=>({...prev,[`${r.id}:${actor}`]:e.target.value}))}><option>Not recorded</option><option>Present</option><option>Absent</option></select> : <span className={`sc-attendance-status ${(r.attendance[actor]??'').toLowerCase().replace(' ','-')}`}>{r.attendance[actor]??'Not recorded'}</span>}</td></tr>)}</tbody></table></div>{role==='stage_manager' && <div className="sc-script-actions"><button className="sc-btn sc-btn-primary" onClick={()=>saveAttendance(r.id)}><Check/>Save attendance</button></div>}</section>)}</div> : <div className="sc-empty"><span className="sc-empty-mark"><Clock3/></span><h3>No rehearsal calls yet</h3><p>Create a call and choose which actors are needed in the room.</p><button className="sc-btn sc-btn-primary" onClick={()=>{setFormError('');setModal('roster');}}><Plus/>Create rehearsal</button></div>}</>}
        </div>}
        {page === 'cues' && production && <div className="sc-content sc-print-area">
          <div className="sc-title-row"><div><p className="sc-eyebrow">Production file · Stage management</p><h1 className="sc-title">Cue sheet</h1><p className="sc-subtitle">{production.title} · scene and line references remain attached as cues change.</p></div><div className="sc-title-actions sc-no-print"><button className="sc-btn" onClick={()=>window.print()}><Printer/>Print sheet</button>{canCueEdit && <button className="sc-btn sc-btn-primary" onClick={()=>openCue()} disabled={!production.scenes.length}><Plus/>Add cue</button>}</div></div>
          <div className="sc-banner sc-no-print"><Zap/><span>All company members can view cue sheets. Only the stage manager can add, edit or remove cues. Changes are saved locally in this preview.</span></div>
          {!canCueEdit && <div className="sc-banner sc-no-print"><ShieldCheck/><span><strong>View only as {ROLE_LABEL[role]}.</strong> Switch the preview role to Stage manager to inspect editing controls; no live permissions are changed.</span></div>}
          <div className="sc-toolbar sc-no-print"><div className="sc-search"><Search/><input className="sc-input" aria-label="Search cues" placeholder="Search cue label or instruction…" value={searchCue} onChange={e=>setSearchCue(e.target.value)}/></div><div className="sc-filter-row"><select className="sc-select" value={filterScene} aria-label="Filter by scene" onChange={e=>setFilterScene(e.target.value)}><option value="all">All scenes</option>{production.scenes.map(s=><option key={s.id} value={s.id}>{s.title}</option>)}</select><span className="sc-result-count">{filteredCues.length} cues</span></div></div>
          <div style={{marginBottom:14}}><p className="sc-eyebrow" style={{marginBottom:3}}>Cue reference · {production.title}</p><div className="sc-panel-note">Prepared for rehearsal · scene and line identifiers are preserved in this local sample</div></div>
          {filteredCues.length ? <div className="sc-table-wrap"><table className="sc-table"><thead><tr><th>Type</th><th>Cue</th><th>Reference</th><th>Instruction</th>{canCueEdit&&<th className="sc-no-print">Actions</th>}</tr></thead><tbody>{filteredCues.map(c=>{const line=lineForCue(c.sceneId,c.lineId);return <tr key={c.id}><td><span className="sc-cue-type">{c.type}</span></td><td className="sc-row-title">{c.label}</td><td><div>{sceneName(c.sceneId)}</div><div className="sc-row-sub">Line {line?.number ?? '—'} · {line?.text || 'Reference text unavailable'} · ref {c.sceneId}:{c.lineId}</div></td><td>{c.instruction}</td>{canCueEdit&&<td className="sc-actions-cell sc-no-print"><button className="sc-icon-btn" aria-label={`Edit ${c.label}`} onClick={()=>openCue(c)}><Pencil/></button><button className="sc-icon-btn" aria-label={`Delete ${c.label}`} onClick={()=>setDeleteCueId(c.id)}><Trash2/></button></td>}</tr>;})}</tbody></table></div> : <div className="sc-empty sc-no-print"><span className="sc-empty-mark"><Zap/></span><h3>{production.cues.length?'No matching cues':'The cue sheet is clear'}</h3><p>{production.cues.length?'Change the scene filter or search term.':'Add the first lighting, sound or set cue when the room is ready.'}</p>{canCueEdit&&<button className="sc-btn sc-btn-primary" onClick={()=>openCue()} disabled={!production.scenes.length}><Plus/>Add cue</button>}</div>}
        </div>}
      </main>
    </div>
    {modal && <div className="sc-modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)setModal('');}}><section ref={dialogRef} className="sc-modal" role="dialog" aria-modal="true" aria-label={modal==='production'?'New production':modal==='invite'?'Add company member':modal==='roster'?'Create rehearsal':'Cue details'} tabIndex={-1}>
      <div className="sc-modal-head"><div><h2>{modal==='production'?'Start a production':modal==='invite'?'Add an existing account':modal==='roster'?'Create rehearsal call':cueEditId?'Edit cue':'Add a cue'}</h2><p>{modal==='production'?'A new working space for your company.':modal==='invite'?'Membership is added immediately in this sample; no invitation email is sent.':modal==='roster'?'Choose a date, time and the actors called into the room.':'Keep the cue anchored to a scene and line.'}</p></div><button className="sc-modal-close" aria-label="Close dialog" onClick={()=>setModal('')}><X/></button></div>
      {formError && <div className="sc-form-error" role="alert">{formError}</div>}
      {modal==='production' && <form onSubmit={saveProduction}><div className="sc-field"><label className="sc-label" htmlFor="new-production-title">Production title</label><input className="sc-input" id="new-production-title" name="title" autoFocus placeholder="e.g. The Importance of Being Earnest" required/></div><div className="sc-field"><label className="sc-label" htmlFor="new-production-director">Creator / director</label><input className="sc-input" id="new-production-director" name="director" placeholder="Your name"/><div className="sc-help">The creator becomes the director in this sample production.</div></div><div className="sc-modal-footer"><button type="button" className="sc-btn" onClick={()=>setModal('')}>Cancel</button><button className="sc-btn sc-btn-primary" type="submit"><Plus/>Create production</button></div></form>}
      {modal==='invite' && <form onSubmit={submitInvite}><div className="sc-field"><label className="sc-label" htmlFor="invite-email">Existing account email</label><input className="sc-input" id="invite-email" type="email" name="email" autoFocus required placeholder="name@example.test"/><div className="sc-help">Fictional directory for demo only. This action adds membership now.</div></div><div className="sc-field"><label className="sc-label" htmlFor="invite-role">Company role</label><select className="sc-select" id="invite-role" name="role">{roleChoices.map(r=><option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</select></div><div className="sc-panel" style={{padding:12,marginTop:5}}><div className="sc-label">Demo account directory</div>{sampleAccounts.map(a=><div key={a.id} style={{fontSize:10,color:'#71675e',padding:'3px 0'}}>{a.email} <span className="sc-panel-note">· {a.name}</span></div>)}</div><div className="sc-modal-footer"><button type="button" className="sc-btn" onClick={()=>setModal('')}>Cancel</button><button type="submit" className="sc-btn sc-btn-primary"><Users/>Add to company</button></div></form>}
      {modal==='roster' && <form onSubmit={saveRoster}><div className="sc-field"><label className="sc-label" htmlFor="roster-title">Rehearsal title</label><input className="sc-input" id="roster-title" name="title" autoFocus placeholder="e.g. Act I blocking" required/></div><div className="sc-field"><label className="sc-label" htmlFor="roster-date">Date and time (UTC)</label><input className="sc-input" id="roster-date" name="date" type="datetime-local" required/><div className="sc-help">Enter the call time in UTC. It will be stored and displayed in UTC.</div></div><div className="sc-field"><span className="sc-label">Called actors</span><div className="sc-chip-list">{production.members.filter(m=>m.role==='actor').map(a=><label key={a.id} className="sc-check-option"><input type="checkbox" name="actors" value={a.name}/>{a.name}</label>)}</div><div className="sc-help">Only actors in this production’s company appear here.</div></div><div className="sc-modal-footer"><button type="button" className="sc-btn" onClick={()=>setModal('')}>Cancel</button><button type="submit" className="sc-btn sc-btn-primary"><Clock3/>Save rehearsal</button></div></form>}
      {modal==='cue' && <form onSubmit={saveCue}><div className="sc-field"><label className="sc-label" htmlFor="cue-type">Cue type</label><select className="sc-select" id="cue-type" name="type" defaultValue={production.cues.find(c=>c.id===cueEditId)?.type??'Lighting'}><option>Lighting</option><option>Sound</option><option>Set</option></select></div><div className="sc-field"><label className="sc-label" htmlFor="cue-label">Cue label</label><input className="sc-input" id="cue-label" name="label" autoFocus required defaultValue={production.cues.find(c=>c.id===cueEditId)?.label??''} placeholder="e.g. House to half"/></div><div className="sc-field"><label className="sc-label" htmlFor="cue-instruction">Instruction</label><textarea className="sc-textarea" id="cue-instruction" name="instruction" required defaultValue={production.cues.find(c=>c.id===cueEditId)?.instruction??''} placeholder="What happens, and when?"/></div><div className="sc-field"><label className="sc-label" htmlFor="cue-scene">Scene reference</label><select className="sc-select" id="cue-scene" name="sceneId" required value={cueSceneDraft} onChange={e=>{const next=Number(e.target.value);setCueSceneDraft(next);setCueLineDraft(production.scenes.find(s=>s.id===next)?.lines[0]?.id??'');}}>{production.scenes.map(s=><option key={s.id} value={s.id}>{s.title} · {s.location}</option>)}</select></div><div className="sc-field"><label className="sc-label" htmlFor="cue-line">Script line reference</label><select className="sc-select" id="cue-line" name="lineId" required value={cueLineDraft} onChange={e=>setCueLineDraft(Number(e.target.value))}>{production.scenes.find(s=>s.id===cueSceneDraft)?.lines.map(line=><option key={line.id} value={line.id}>Line {line.number}{line.text ? ` — ${line.text}` : ' — blank line'}</option>)}</select><div className="sc-help">The selected line belongs to this scene; its stable line ID is stored with the cue.</div></div><div className="sc-modal-footer"><button type="button" className="sc-btn" onClick={()=>{setModal('');setCueEditId(null);}}>Cancel</button><button type="submit" className="sc-btn sc-btn-primary"><Check/>Save cue</button></div></form>}
    </section></div>}
    {deleteCueId !== null && <div className="sc-modal-backdrop"><section ref={dialogRef} className="sc-modal" role="alertdialog" aria-modal="true" aria-label="Confirm cue deletion" tabIndex={-1}><div className="sc-modal-head"><div><h2>Remove this cue?</h2><p>The cue and its local reference will be removed from this sample sheet.</p></div><button className="sc-modal-close" aria-label="Close confirmation" onClick={()=>setDeleteCueId(null)}><X/></button></div><div className="sc-form-error">This cannot be undone in this browser session once the sample data is reset.</div><div className="sc-modal-footer"><button className="sc-btn" onClick={()=>setDeleteCueId(null)}>Keep cue</button><button className="sc-btn sc-btn-danger" onClick={deleteCue}><Trash2/>Remove cue</button></div></section></div>}
    {toast && <div className="sc-toast" role="status">{toast}</div>}
  </div>;
}
export default Workspace;
