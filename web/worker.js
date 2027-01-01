// This is a classic worker. Both the interpreter and the game run off the UI thread.
let dispatch;

async function inflate(encoded) {
  const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}

async function boot(bundle) {
  const files = new Map();
  await Promise.all(Object.entries(bundle).map(async ([name, data]) => {
    files.set(name, await inflate(data));
  }));
  // A synthetic URL lets Pyodide resolve relative names even for file:// downloads.
  // All runtime lookups are fulfilled locally. Unexpected paths fail closed.
  const root = 'https://momokuri.invalid/';
  self.fetch = async input => {
    const url = new URL(input.url || input, root);
    const name = url.pathname.slice(1);
    if (url.origin + '/' !== root || !files.has(name)) throw Error('Missing local file ' + name);
    const type = name.endsWith('.wasm') ? 'application/wasm' : 'application/octet-stream';
    return new Response(files.get(name), {headers: {'Content-Type': type}});
  };
  for (const file of ['pyodide.js', 'pyodide.asm.js']) {
    const script = URL.createObjectURL(new Blob([files.get(file)], {type:'text/javascript'}));
    try { importScripts(script); } finally { URL.revokeObjectURL(script); }
  }
  const py = await loadPyodide({indexURL: root});
  const decoder = new TextDecoder();
  py.FS.mkdir('momokuri');
  const engine = JSON.parse(decoder.decode(files.get('engine.json')));
  for (const [name, body] of Object.entries(engine)) py.FS.writeFile('momokuri/' + name, body);
  py.runPython(decoder.decode(files.get('bridge.py')));
  dispatch = py.globals.get('dispatch');
  files.clear();
}

self.onmessage = async ({data}) => {
  try {
    if (data.bundle) {
      await boot(data.bundle);
      self.postMessage({ready:true});
    } else {
      const progress = (done, total) => self.postMessage({progress:{done, total}});
      self.postMessage(JSON.parse(dispatch(JSON.stringify(data), progress)));
    }
  } catch (error) {
    if(!dispatch)console.error(error);
    self.postMessage({error:String(error), fatal:!dispatch});
  }
};
