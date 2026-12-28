// Shared by every page: badge icons drawn like the game (shield, symbol, tier colour).
const ASSET_BASE=document.currentScript.src?new URL('.',document.currentScript.src).href:'';   // the folder this file is in
const BIG_ICON=new Set(['Lurker','Formless Shooter']);                             // drawn larger in the game
const badgeSlug=n=>n.toLowerCase().replace(/[^a-z]+/g,'-').replace(/^-|-$/g,'');
function badgeIcon(name,tier,size,tip=true){
  const src=(window.BADGE_ICONS||{})[name]||`${ASSET_BASE}badges/${badgeSlug(name)}.png`;
  const mark=`<i${BIG_ICON.has(name)?' class="big"':''} style="--g:url('${src}')"></i>`;
  return `<span class="bi t-${tier||'none'}" role="img" aria-label="${tier?tier+' ':''}${name}"${size?` style="--s:${size}px"`:''}${tip?` data-tipb="${name}" data-tier="${tier||''}"`:''}>${mark}</span>`;
}
// coins to level a build from a new character to 85 overall; table = [attribute][planned value]
const coinsTo85=(stats,table)=>stats.reduce((sum,v,i)=>sum+table[i][v],0);
const COIN_TIP='In-game coins to take a new character with this build to 85 overall, where every stat is at its planned value';
const coinText=n=>`<span class="coin" title="${COIN_TIP}">Coins to 85 <b>${n.toLocaleString('en-US')}</b></span>`;
