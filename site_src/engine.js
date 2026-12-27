// Stands in for the desktop app's local server: answers the pages' /api/ calls inside the browser.
(function(){
  const real=window.fetch.bind(window), jobs={};
  const answer=(o,status=200)=>new Response(typeof o==='string'?o:JSON.stringify(o),{status,headers:{'Content-Type':'application/json'}});
  class Py{
    constructor(){this.w=new Worker('worker.js',{type:'module'}); this.n=0; this.wait={};
      this.w.onmessage=e=>{const {id,ok,error}=e.data,p=this.wait[id]; delete this.wait[id]; error?p[1](Error(error)):p[0](ok);};
      this.w.onerror=e=>{for(const k in this.wait)this.wait[k][1](Error(e.message||'the solver could not start')); this.wait={};};}
    call(op,m={}){return new Promise((a,b)=>{const id=++this.n; this.wait[id]=[a,b]; this.w.postMessage({id,op,...m});});}
  }
  let main, pool;
  const boss=()=>main??=new Py();
  const few=navigator.deviceMemory&&navigator.deviceMemory<=4;       // each solver needs a few hundred MB
  const size=Math.max(1,Math.min(few?3:8,(navigator.hardwareConcurrency||4)-1));

  let queue=Promise.resolve();                                       // one search at a time
  async function search(body,job){
    const stage=s=>{if(s)job.stage=s;};
    stage(pool?'starting':'loading the solver (the first time takes longer)');
    await boss().call('warm');                                       // first, so the solvers below load from the browser cache
    pool??=Array.from({length:size},()=>new Py());
    let r=JSON.parse(await boss().call('start',{body}));
    while(!r.result){
      stage(r.stage); if(r.frames!=null)job.frames=r.frames;
      const step=Math.max(1,Math.min(r.fn==='_bound'?60:4,Math.ceil(r.count/(size*4)))), parts=[]; let next=0;
      await Promise.all(pool.map(async p=>{
        while(next<r.count){const i=next; next+=step;
          parts[i/step]=await p.call('work',{body:await boss().call('chunk',{i,size:step})});}
      }));
      r=JSON.parse(await boss().call('feed',{parts}));
    }
    job.frames=r.frames; job.result=r.result;
  }
  function reset(){for(const p of [main,...(pool||[])])p?.w.terminate(); main=pool=undefined;}

  window.fetch=async(url,opt)=>{
    if(typeof url!=='string'||!url.startsWith('/api/'))return real(url,opt);
    if(url==='/api/data')return real('data/data.json');
    if(url.startsWith('/api/limits/'))return real(`data/limits/${url.slice(12)}.json`);
    if(url.startsWith('/api/job/')){const j=jobs[url.slice(9)]; return j?answer(j):answer({error:'no such job'},404);}
    if(url==='/api/eval'){try{return answer(await boss().call('evaluate',{body:opt.body}));}catch(e){return answer({error:e.message},400);}}
    if(url==='/api/solve'){
      const id=Math.random().toString(36).slice(2,12), job=jobs[id]={id,status:'queued',stage:'queued'};
      queue=queue.then(async()=>{job.status='running';
        try{await search(opt.body,job); job.status='done';}catch(e){job.status='error'; job.error=e.message; reset();}});
      return answer({job:id});}
    return answer({error:'not available on the website'},404);
  };
  try{localStorage.removeItem('bf_job');}catch(e){}                  // a search ends when its page closes
  const css=document.createElement('style'); css.textContent='[data-ab],#abbtn{display:none!important}'; document.head.append(css);   // "Build in game" needs the desktop app
})();
