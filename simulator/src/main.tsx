import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import './styles/index.css';

const rootEl = document.getElementById('root');
if (!rootEl) {
  throw new Error('Root element #root not found');
}

// Headless pilot pages (`?pacing=pilot`, set by proxy/sim-runner.mjs) have no viewer: pilots only see optical camera
// captures through the proxy. There:
//  - StrictMode's dev-only double render / double effect mount (a second SimEngine boot) is skipped;
//  - the HUD overlay is hidden (`&hud=1` keeps it). Its camera tiles are blitted ~22x/s and composited for nobody,
//    about 7 % of a core per pilot; the 3D viewport stays visible (rendered at the pilot main-view rate).
// Interactive pages keep StrictMode and the full UI.
const pageParams = new URLSearchParams(window.location.search);
const pilotPacing = pageParams.get('pacing') === 'pilot';
if (pilotPacing && pageParams.get('hud') !== '1') {
  const style = document.createElement('style');
  style.id = 'pilot-pacing-hide-hud';
  style.textContent = '.sim-app-root > :not(.sim-viewport) { display: none !important; }';
  document.head.appendChild(style);
}

ReactDOM.createRoot(rootEl).render(
  pilotPacing ? (
    <App />
  ) : (
    <React.StrictMode>
      <App />
    </React.StrictMode>
  ),
);
