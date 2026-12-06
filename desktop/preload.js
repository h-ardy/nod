// The only bridge between the panel and the app: read the daemon's port and token, say whether
// the panel is open (so clicks pass through while it is closed), take the keyboard while a change
// note is being typed, hear when the corner changes, and read the agent's units for the month.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('nodApp', {
  config: () => ipcRenderer.invoke('nod:config'),
  setExpanded: (open) => ipcRenderer.send('nod:expanded', !!open),
  setTyping: (on) => ipcRenderer.send('nod:typing', !!on),
  onCorner: (fn) => ipcRenderer.on('corner', (_e, corner) => fn(corner)),
  usage: () => ipcRenderer.invoke('nod:usage'),
});
