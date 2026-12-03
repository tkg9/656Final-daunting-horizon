import './_current.css';

// Extracted from the public StageCraft templates/base.html and templates/home.html.
// Django URL tags resolve locally; authentication is fixed to signed-out.
export function Current() {
  return <div className="sc-current">
    <nav><a href="#home">StageCraft</a><a href="#login" onClick={event => { event.preventDefault(); window.alert('Current-site reference only. Use the redesigned preview to explore sign-in.'); }}>Log in</a></nav>
    <h1>StageCraft</h1>
    <p>Theater production management from script to stage.</p>
    <p><a href="#login" onClick={event => { event.preventDefault(); window.alert('Current-site reference only. No live authentication is connected.'); }}>Log in</a> to manage your productions.</p>
  </div>;
}
