// One Python (Pyodide) instance. The page starts one coordinator and several solvers from this file.
const PYODIDE='https://cdn.jsdelivr.net/pyodide/v314.0.8/full/';
let py, B, mathReady; const positions={};
const ready=(async()=>{
  const {loadPyodide}=await import(PYODIDE+'pyodide.mjs');
  const [p,zip]=await Promise.all([loadPyodide({indexURL:PYODIDE}),fetch('pbopt.zip').then(r=>{if(!r.ok)throw Error('pbopt.zip '+r.status);return r.arrayBuffer();})]);
  p.unpackArchive(zip,'zip',{extractDir:'/app'});
  p.runPython("import sys; sys.path.insert(0,'/app')");
  py=p; B=p.pyimport('browser');
})();
ready.catch(()=>{});
const math=()=>mathReady??=py.loadPackage(['numpy','scipy']);
const position=p=>positions[p]??=fetch(`data/limits/${p}.json`).then(r=>{if(!r.ok)throw Error('cap table '+r.status);return r.text();}).then(t=>B.load_position(t));
const ops={
  async evaluate(m){await position(JSON.parse(m.body).frame.pos); return B.evaluate(m.body);},
  async warm(){await math();},
  async start(m){await math(); await Promise.all([].concat(JSON.parse(m.body).pos).map(position)); return B.start(m.body);},
  async chunk(m){return B.chunk(m.i,m.size);},
  async feed(m){const l=py.toPy(m.parts); try{return B.feed(l);}finally{l.destroy();}},
  async work(m){await math(); return B.work(m.body);},
};
onmessage=async e=>{
  const m=e.data;
  try{await ready; postMessage({id:m.id,ok:await ops[m.op](m)});}
  catch(x){postMessage({id:m.id,error:String(x.message||x).trim().split('\n').pop()});}
};
