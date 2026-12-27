// Shared by every page: badge icons drawn like the game (shield, symbol, tier colour).
const ASSET_BASE=document.currentScript.src?new URL('.',document.currentScript.src).href:'';   // the folder this file is in
const BIG_ICON=new Set(['Lurker','Formless Shooter']);                             // drawn larger in the game
const badgeSlug=n=>n.toLowerCase().replace(/[^a-z]+/g,'-').replace(/^-|-$/g,'');
function badgeIcon(name,tier,size,tip=true){
  const src=(window.BADGE_ICONS||{})[name]||`${ASSET_BASE}badges/${badgeSlug(name)}.png`;
  const mark=`<i${BIG_ICON.has(name)?' class="big"':''} style="--g:url('${src}')"></i>`;
  return `<span class="bi t-${tier||'none'}" role="img" aria-label="${tier?tier+' ':''}${name}"${size?` style="--s:${size}px"`:''}${tip?` data-tipb="${name}" data-tier="${tier||''}"`:''}>${mark}</span>`;
}
