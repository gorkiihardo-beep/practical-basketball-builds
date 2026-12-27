// What is still possible after the player's picks. Same rules as pbopt/sim.py: caps, linked stats and
// the upgrade bar. Exact, and fast enough to run on every click.
// rows: cap-table rows ([h,ws,w,body,anomaly,measured, ...22 caps], row.p = position)
// rules: {links:[[from,to,gap]], ratio:{pos:x}, tierBreak, tier2}
function makeReach(rows,rules,OFF=6){
  const N=22, {links,ratio,tierBreak:TB,tier2:T2}=rules;
  const bar=rows.map(r=>{if(r.bar===undefined){let s=0;for(let i=0;i<N;i++)s+=r[OFF+i]-25;r.bar=Math.floor(ratio[r.p]*s+1e-9);}return r.bar;});
  // lowest stat line that has these values, and what it costs
  const close=s=>{s=s.slice();for(let ch=true;ch;){ch=false;for(const [f,t,g] of links)if(s[t]<s[f]-g){s[t]=s[f]-g;ch=true;}}
    let c=0;for(const v of s)c+=Math.min(v,TB)-25+T2*Math.max(0,v-TB);return {s,c};};
  const fits=(n,q)=>{if(q.c>bar[n])return false;const r=rows[n];for(let i=0;i<N;i++)if(q.s[i]>r[OFF+i])return false;return true;};
  const merge=(a,o)=>{const s=a.slice();for(const i in o)if(o[i]>s[i])s[i]=o[i];return s;};
  // every way to meet all picks at once: one stat line per combination, without the ones that ask for more than another
  function ways(mins,groups){
    let L=[close(merge(Array(N).fill(25),mins)).s];
    for(const alts of groups){
      const all=[],seen=new Set();
      for(const a of L)for(const o of alts){const s=close(merge(a,o)).s,k=s.join();if(!seen.has(k)){seen.add(k);all.push(s);}}
      L=all.filter(a=>!all.some(b=>b!==a&&b.every((v,i)=>v<=a[i])));
    }
    return L;
  }
  return {
    ways,
    // highest value of stat k on any frame; 0 = the other picks already do not fit together
    max(k,W){
      let best=24;
      for(const s of W){
        const at=[],q=v=>at[v]??=close(merge(s,{[k]:v}));
        for(let n=0;n<rows.length&&best<99;n++)while(best<99&&fits(n,q(best+1)))best++;
      }
      return best<25?0:best;
    },
    // the combinations at least one frame can do
    keep(W){return W.filter(s=>this.any([s]));},
    // what every one of these combinations gives each stat, whichever way the picks are met
    floor(W){return Array.from({length:N},(_,i)=>Math.min(...W.map(s=>s[i])));},
    any(W){const Q=W.map(close);for(let n=0;n<rows.length;n++)if(Q.some(q=>fits(n,q)))return true;return false;},
    frames(W){const Q=W.map(close);return rows.filter((_,n)=>Q.some(q=>fits(n,q)));},
  };
}
if(typeof module!=='undefined')module.exports={makeReach};
