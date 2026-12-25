"use strict";
const tg = window.Telegram?.WebApp;
const $ = id => document.getElementById(id);
const SITE = "https://dsipsmule.one";
const catalog = {
  community: [
    ["anon","◈","Анонимка","Передай сообщение без имени.","button1","activity-anon.webp"],
    ["song","♫","Предложить песню","Трек, который должен услышать клуб.","button2","activity-song.webp"],
    ["rate","◎","Оценить трек","Честное мнение о твоём исполнении.","button3","activity-rate.webp"],
    ["day","✦","Песня дня","Открой что-нибудь неожиданное.","button4","activity-day.webp"],
    ["promo","↗","Промо","Дай своему треку больше слушателей.","button6","activity-promo.webp"],
    ["ask","✧","Спросить Ведьмака","Задай вопрос AI-персонажу.",null,"activity-ask.webp"],
    ["draw","✎","Нарисовать картинку","Опиши идею — нейросеть создаст изображение.",null,"activity-draw.webp"],
    ["chat","☏","Поговорить с ботом","Беседы, приветствия и немного настроения.",null,"activity-chat.webp"],
  ],
  fun: [
    ["ded","♜","Дедометр","Общий градус ворчания во всех чатах.",null,"activity-ded.webp"],
    ["guess","♫","Угадай песню","Узнай название по эмодзи.",null,"activity-guess.webp"],
    ["mood","◐","Настроение Ведьмака","Выбери характер деда на час.",null,"activity-mood.webp"],
    ["prediction","✧","Предсказание","Что ждёт твой голос сегодня?",null,"activity-prediction.webp"],
    ["pole","◎","Поле чудес","Буква за буквой — угадай слово.",null,"activity-pole.webp"],
    ["casino","♢","Казино","Крути барабаны и лови удачу.",null,"activity-casino.webp"],
    ["random","♪","Случайная песня","Музыкальная находка из Last.fm.",null,"activity-random.webp"],
    ["cat","♧","Котик","Немного мурчания в твоём дне.",null,"activity-cat.webp"],
    ["meme","☺","Мем","Серьёзность подождёт.",null,"activity-meme.webp"],
  ],
  social: [
    ["titles","♛","Титулы сообщества","Общие итоги голосований во всех чатах.",null,"activity-titles.webp"],
    ["passport","▤","Паспорт сквада","Один на всю жизнь. Дед подпись не меняет.",null,"activity-passport.webp"],
    ["order","✦","Твой орден","Постоянная награда за вокальные подвиги.",null,"activity-order.webp"],
    ["halllist","♜","Зал славы и позора","Посмотри, о ком говорит клуб.",null,"activity-halllist.webp"],
    ["hall","◇","Номинация","Кто заслужил место в истории?",null,"activity-hall.webp"],
    ["vote","✓","Голосование","Поддержи своего номинанта.",null,"activity-vote.webp"],
  ],
};
const games = [
  {id:"bard",title:"Испытание барда",tag:"I · РИТМ",copy:"Попадай в музыкальные акценты четырьмя рунами.",meta:"3 сложности · лидерборд",module:"/bard-game.js?v=8",export:"renderBardGame",styles:["/bard-game.css?v=7"],scene:"bard"},
  {id:"grimoire",title:"Гримуар ведьмака",tag:"II · СЛОВА",copy:"Разгадай тайное слово за шесть попыток.",meta:"5/6 букв · слово дня",module:"/grimoire-game.js?v=2",export:"renderGrimoireGame",styles:["/grimoire-game.css?v=4"],scene:"grimoire"},
  {id:"signs",title:"Знаки ведьмака",tag:"III · ПАМЯТЬ",copy:"Запомни последовательность и повтори в такт.",meta:"4 знака · рекорды",module:"/signs-game.js?v=1",export:"renderSignsGame",styles:["/grimoire-game.css?v=4","/signs-game.css?v=1"],scene:"signs"},
  {id:"alchemy",title:"Алхимия слов",tag:"IV · АЛХИМИЯ",copy:"Составляй слова из букв и раскрывай рецепты.",meta:"Слова · таблица лидеров",module:"/alchemy-game.js?v=2",export:"renderAlchemyGame",styles:["/grimoire-game.css?v=4","/alchemy-game.css?v=1"],scene:"alchemy"},
];
const inputCommands = {
  ask:["О чём спросим Ведьмака?","Например: как перестать волноваться перед выступлением?"],
  draw:["Какую картинку нарисовать?","Например: кот с гитарой в золотом свете"],
  hall:["Имя номинанта","Никнейм участника"],
  vote:["Имя номинанта","Никнейм из зала славы или позора"],
};
const ART_FALLBACK="/assets/activity-fallback.webp?v=1";
const artworkURL=file=>file?"/assets/"+file+"?v=1":ART_FALLBACK;
const fallbackImages = {anon:"anon.png",song:"sing.png",rate:"rate.png",promo:"piar.png",ask:"ask.png",prediction:"prediction.png",pole:"pole.png",casino:"casino.png",halllist:"halllist.png",hall:"hall.png",vote:"vote.png",help:"help.png"};
const allActivities=Object.values(catalog).flat();
const activity=id=>allActivities.find(item=>item[0]===id);
const sections=new Set(["home","activities","games","club"]);
let screen="home",returnSection="activities",current=null,currentGame=null,data={messages:[]},pending=false,authenticated=false;
let gameScope=null,gameGeneration=0,failedAction=null;
const blobs=new Map(),mediaJobs=new Map(),styleJobs=new Map();

function notice(text){$("notice").textContent=text||"";$("notice").hidden=!text;}
function theme(){
  document.documentElement.dataset.theme="dark";
  for(const [method,color] of [["setHeaderColor","#10110f"],["setBackgroundColor","#10110f"],["setBottomBarColor","#171916"]]){
    try{tg?.[method]?.(color);}catch{}
  }
}
theme();
try{tg?.ready();tg?.expand();tg?.onEvent("themeChanged",theme);}catch{}
function api(path,options={}){
  return fetch(path,{...options,credentials:"same-origin",cache:"no-store",headers:{...options.headers,"X-Telegram-Init-Data":tg?.initData||""}}).then(async response=>{
    if(!response.ok){const error=await response.json().catch(()=>({}));throw Object.assign(new Error(error.error||"Не удалось связаться с ботом"),{status:response.status});}
    return response;
  });
}
function safeURL(value){try{const url=new URL(value);return url.protocol==="https:"&&!url.username&&!url.password?url.href:null;}catch{return null;}}
function openLink(url){
  const safe=safeURL(url);if(!safe)return;
  if(new URL(safe).hostname==="t.me"&&tg?.initData){try{tg.openTelegramLink(safe);return;}catch{}}
  if(tg?.initData){try{tg.openLink(safe);return;}catch{}}
  window.open(safe,"_blank","noopener,noreferrer");
}
function haptic(kind="success"){try{tg?.HapticFeedback?.notificationOccurred(kind);}catch{}}
function textContent(container,raw,mode){
  let clean=String(raw||"");
  clean=mode==="HTML"?clean.replace(/<[^>]*>/g,"").replace(/&lt;/g,"<").replace(/&gt;/g,">").replace(/&quot;/g,'"').replace(/&#39;/g,"'").replace(/&amp;/g,"&"):clean.replace(/\*\*/g,"");
  for(const part of clean.split(/(https:\/\/[^\s<>]+)/g)){
    if(part.startsWith("https://")&&safeURL(part)){const link=document.createElement("a");link.href=part;link.textContent=part;link.addEventListener("click",event=>{event.preventDefault();openLink(part);});container.append(link);}
    else container.append(document.createTextNode(part));
  }
}
function node(tag,cls,text){
  const element=document.createElement(tag);if(cls)element.className=cls;if(text!==undefined)element.textContent=text;return element;
}
async function mediaURL(key){
  if(blobs.has(key))return blobs.get(key);
  if(!mediaJobs.has(key))mediaJobs.set(key,api("/api/media/"+encodeURIComponent(key)).then(r=>r.blob()).then(blob=>{
    const url=URL.createObjectURL(blob);blobs.set(key,url);mediaJobs.delete(key);return url;
  }).catch(error=>{mediaJobs.delete(key);throw error;}));
  return mediaJobs.get(key);
}
function assignArtwork(image,source,fail){
  const candidates=[...new Set([source,ART_FALLBACK])];let index=0;
  image.onerror=()=>{index++;if(index<candidates.length){image.src=candidates[index];}else{image.onerror=null;fail?.();}};
  image.src=candidates[0];
}
function renderFeatureImage(force=false){
  const image=$("feature-image"),art=current?.[5],filename=fallbackImages[current?.[0]];
  const url=art?artworkURL(art):filename?"/assets/"+filename:"";
  const hasPhoto=(data.messages||[]).some(m=>m.kind==="photo"&&(m.media||m.url));
  image.hidden=!url||(hasPhoto&&!force);
  if(url){image.alt=current?.[2]||"";image.decoding="async";assignArtwork(image,url,()=>{image.hidden=true;});}
  else{image.onerror=null;image.removeAttribute("src");}
}
function renderMessages(){
  const messages=Array.isArray(data.messages)?data.messages:[];
  const activeMedia=new Set(messages.map(m=>m.media).filter(Boolean));
  for(const [key,url] of blobs)if(!activeMedia.has(key)){URL.revokeObjectURL(url);blobs.delete(key);}
  $("messages").replaceChildren();
  for(const message of messages){
    const card=node("article","message");
    if(message.author==="user"){card.classList.add("own-message");card.append(node("small","message-author","Ты"));}
    else card.append(node("small","message-author","Ведьмак"));
    if(message.media||message.url){
      const media=document.createElement(message.kind==="photo"?"img":"audio");
      if(message.kind==="photo"){media.alt="Изображение от бота";media.loading="lazy";}else{media.controls=true;media.preload="metadata";}
      const unavailable=()=>{if(!card.isConnected)return;media.remove();card.append(node("small","media-error",message.kind==="photo"?"Не удалось загрузить изображение.":"Не удалось загрузить аудио."));if(message.kind==="photo")renderFeatureImage(true);};
      media.addEventListener("error",unavailable,{once:true});
      if(message.url&&safeURL(message.url))media.src=safeURL(message.url);
      else if(message.media)mediaURL(message.media).then(url=>{if(media.isConnected)media.src=url;else if(!(data.messages||[]).some(m=>m.media===message.media)){URL.revokeObjectURL(url);blobs.delete(message.media);}}).catch(unavailable);
      card.append(media);
    }
    if(message.text){const p=document.createElement("p");textContent(p,message.text,message.parse_mode);card.append(p);}
    if(Array.isArray(message.buttons)){
      const row=node("div","message-buttons");
      for(const button of message.buttons.flat()){
        const control=node("button","",button.text);control.type="button";
        control.addEventListener("click",()=>{if(button.url)return openLink(button.url);if(button.callback)void perform({action:"callback",callback:button.callback});});
        row.append(control);
      }
      card.append(row);
    }
    $("messages").append(card);
  }
  renderFeatureImage();updateComposer();updateResume();
}
function updateComposer(){
  const state=data.state||"";
  $("composer").hidden=!(state||data.playing||data.guessing||current?.[0]==="chat");
  $("command-form").hidden=!current||!inputCommands[current[0]];
  if(current&&inputCommands[current[0]])$("composer").hidden=true;
  $("attachments").hidden=state!=="anon_waiting_text";
  const labels={anon_waiting_text:"Текст анонимки или подпись к вложению",song_waiting_text:"Название песни или ссылка",rate_waiting_link:"Ссылка на исполнение в Smule",promote_waiting_link:"Ссылка на трек"};
  $("composer-label").textContent=labels[state]||(data.guessing?"Название песни":data.playing?"Буква или слово":"Сообщение боту");
  $("quick-replies").replaceChildren();
}
function updateResume(){$("resume").hidden=!(authenticated&&(data.state||data.playing||data.guessing));}
function backButton(show){try{show?tg?.BackButton?.show():tg?.BackButton?.hide();}catch{}}
function clearGame(){
  gameGeneration++;gameScope?.abort();gameScope=null;currentGame=null;
  $("main").className="";$("main").replaceChildren();$("main").hidden=true;
  $("game-status").hidden=true;$("game-status").replaceChildren();
}
function reveal(name){
  for(const key of ["home","activities","games","club","workspace","game-workspace"])$(key).hidden=key!==name;
  screen=name;$("app-shell").classList.toggle("is-game",name==="game-workspace");
  $("app-shell").classList.toggle("is-workspace",name==="workspace");
  document.querySelector(".app-footer").hidden=name==="game-workspace";
  document.querySelector(".bottom-nav").hidden=name==="game-workspace";
  const selected=sections.has(name)?name:name==="game-workspace"?"games":returnSection;
  document.querySelectorAll(".bottom-nav button").forEach(button=>{
    if(button.dataset.section===selected)button.setAttribute("aria-current","page");
    else button.removeAttribute("aria-current");
  });
  backButton(!sections.has(name)||name!=="home");
  window.scrollTo({top:0,behavior:"instant"});
}
function showSection(section="home"){
  if(!sections.has(section))section="home";
  if(screen==="game-workspace")clearGame();
  reveal(section);updateResume();
}
function goBack(){
  if(screen==="game-workspace"){showSection("games");return;}
  if(screen==="workspace"){showSection(returnSection);return;}
  showSection("home");
}
function showWorkspace(item,from=screen){
  if(screen==="game-workspace")clearGame();
  returnSection=sections.has(from)?from:returnSection;
  current=item;reveal("workspace");
  $("workspace-title").textContent=item[2];$("workspace-description").textContent=item[3];
  const input=inputCommands[item[0]];
  if(input){$("command-label").textContent=input[0];$("command-text").placeholder=input[1];$("command-text").value="";$("command-text").required=true;}
  $("category").hidden=!["hall","vote"].includes(item[0]);
  renderMessages();
}
async function openItem(item){
  if(pending)return;
  if(!authenticated){notice("Открой приложение через Telegram-бота, чтобы пользоваться активностями.");return;}
  data={...data,messages:[],state:null,playing:false,guessing:false};
  $("message-text").value="";$("file").value="";notice("");showWorkspace(item);
  if(!inputCommands[item[0]])await perform(item[4]?{action:"callback",callback:item[4]}:{action:"command",command:item[0]});
}
function resumeActivity(){
  if(!authenticated)return;
  notice("");showWorkspace(["resume","",data.playing?"Поле чудес":data.guessing?"Угадай песню":"Продолжить контракт","Твой незавершённый контракт. Продолжи с текущего шага."]);
}
function requestId(){
  if(typeof crypto.randomUUID==="function")return crypto.randomUUID();
  return [...crypto.getRandomValues(new Uint8Array(16))].map(value=>value.toString(16).padStart(2,"0")).join("");
}
async function perform(body,file=null){
  if(pending)return false;
  if(!authenticated){notice("Открой приложение через Telegram-бота, чтобы пользоваться функциями.");return false;}
  pending=true;$("busy").hidden=false;notice("");
  const actionButtons=".screen:not(#game-workspace) button, .bottom-nav button";
  document.querySelectorAll(actionButtons).forEach(button=>button.disabled=true);
  const signature=JSON.stringify(body),id=failedAction?.signature===signature&&failedAction?.file===file?failedAction.id:requestId();
  try{
    let response;
    if(file){const form=new FormData();form.append("request_id",id);form.append("text",body.text||"");form.append("kind",body.kind);form.append("file",file);response=await api("/api/upload",{method:"POST",body:form});}
    else response=await api("/api/action",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({...body,request_id:id})});
    data=await response.json();failedAction=null;renderMessages();$("messages").lastElementChild?.scrollIntoView({behavior:"smooth",block:"nearest"});haptic();return true;
  }catch(error){
    if(!error.status)failedAction={signature,file,id};else failedAction=null;
    notice(error.message);haptic("error");return false;
  }finally{
    pending=false;$("busy").hidden=true;document.querySelectorAll(actionButtons).forEach(button=>button.disabled=false);updateResume();
  }
}
// Same-origin module imports and API calls authenticate via the bot's opaque
// Secure/HttpOnly cookie. The site token never enters this JS environment.
async function ensureGameSession(){
  const response=await api("/api/game-session",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});
  const result=await response.json();
  if(!result.ready)throw new Error("Не удалось открыть игровую сессию.");
}
function loadStyles(url){
  if(!styleJobs.has(url))styleJobs.set(url,new Promise((resolve,reject)=>{
    const style=document.createElement("link");style.rel="stylesheet";style.href=url;
    style.onload=()=>resolve();style.onerror=()=>{styleJobs.delete(url);style.remove();reject(new Error("Не удалось загрузить оформление игры."));};
    document.head.append(style);
  }));
  return styleJobs.get(url);
}
function showGameStatus(message,game=null){
  const status=$("game-status");status.replaceChildren(node("p","",message));status.hidden=false;
  if(game){const retry=node("button","primary","Попробовать снова");retry.type="button";retry.addEventListener("click",()=>void openGame(game));status.append(retry);}
}
async function openGame(game){
  if(!game||pending)return;
  if(!authenticated){notice("Открой приложение через Telegram-бота, чтобы играть и сохранять рекорды.");return;}
  clearGame();const generation=++gameGeneration;currentGame=game;gameScope=new AbortController();const scope=gameScope;
  notice("");$("game-title").textContent=game.title;reveal("game-workspace");showGameStatus("Открываем испытание…");
  try{
    await ensureGameSession();
    if(scope.signal.aborted||generation!==gameGeneration)return;
    await Promise.all(game.styles.map(loadStyles));
    if(scope.signal.aborted||generation!==gameGeneration)return;
    const module=await import(game.module);
    if(scope.signal.aborted||generation!==gameGeneration)return;
    const render=module[game.export];
    if(typeof render!=="function")throw new Error("Игровой модуль временно недоступен.");
    $("main").hidden=false;$("game-status").hidden=true;
    await render(scope.signal);
    if(!scope.signal.aborted)window.scrollTo({top:0,behavior:"instant"});
  }catch(error){
    if(scope.signal.aborted||generation!==gameGeneration)return;
    $("main").hidden=true;showGameStatus(error.message||"Игра временно недоступна.",game);
  }
}
function activityCard(item){
  const card=node("button","activity-card");card.type="button";card.dataset.activity=item[0];
  card.classList.add("has-art");
  const image=node("img","activity-art");image.alt="";image.setAttribute("aria-hidden","true");image.loading="lazy";image.decoding="async";
  assignArtwork(image,artworkURL(item[5]),()=>{image.remove();card.classList.remove("has-art");});card.append(image);
  card.append(node("span","card-icon",item[1]),node("span","card-arrow","↗"),node("strong","",item[2]),node("small","",item[3]));
  card.addEventListener("click",()=>void openItem(item));return card;
}
function gameScene(game){
  const scene=node("div","game-scene game-scene-"+game.scene);scene.setAttribute("aria-hidden","true");
  const runes=node("div","scene-runes");
  const glyphs=game.scene==="bard"?["◆","✦","◈","●"]:game.scene==="grimoire"?["З","А","М","О","К"]:game.scene==="signs"?["△","◇","⬡","▽"]:["А","Л","Х","И","М","А"];
  for(const glyph of glyphs)runes.append(node("b","",glyph));scene.append(runes,node("span","scene-tag",game.tag));return scene;
}
function gameCard(game,compact=false){
  const card=node("button","game-card");card.type="button";card.dataset.game=game.id;
  card.append(gameScene(game));
  const copy=node("div","game-card-copy");
  copy.append(node("strong","",game.title),node("p","",game.copy),node("small","",game.meta),node("span","game-cta",compact?"Играть →":"Начать испытание →"));
  card.append(copy);card.addEventListener("click",()=>void openGame(game));return card;
}
for(const [section,items] of Object.entries(catalog))for(const item of items)$(section).append(activityCard(item));
for(const id of ["anon","song","ask","draw"])$("quick-activities").append(activityCard(activity(id)));
for(const game of games){$("all-games").append(gameCard(game));}
for(const game of [games[0],games[1]])$("featured-games").append(gameCard(game,true));
for(const id of ["guess","pole","casino"])$("legacy-games").append(activityCard(activity(id)));

$("command-form").addEventListener("submit",async event=>{
  event.preventDefault();if(!current)return;
  let text=$("command-text").value.trim(),command=current[0];
  if(["hall","vote"].includes(command))text=$("category").value+" "+text;
  await perform({action:"command",command,text});
});
$("composer").addEventListener("submit",async event=>{
  event.preventDefault();
  const file=!$("attachments").hidden?$("file").files[0]:null;
  const kind=file?.type.startsWith("image/")?"photo":$("file-kind").value;
  if(file&&file.size>(kind==="photo"?10:20)*1024*1024)return notice("Файл слишком большой: фото до 10 МБ, аудио до 20 МБ.");
  if(await perform({action:"message",text:$("message-text").value.trim(),kind},file)){$("message-text").value="";$("file").value="";}
});
$("file").addEventListener("change",()=>{const file=$("file").files[0];if(file)$("file-kind").value=file.type.startsWith("image/")?"photo":data.state==="anon_waiting_text"?"voice":"audio";});
$("back").addEventListener("click",goBack);$("game-back").addEventListener("click",goBack);
try{tg?.BackButton?.onClick(goBack);}catch{}
document.querySelector(".brand").addEventListener("click",event=>{event.preventDefault();showSection("home");});
$("resume").addEventListener("click",resumeActivity);
$("reset").addEventListener("click",async()=>{if(await perform({action:"reset"}))showSection(returnSection);});
$("help").addEventListener("click",()=>void openItem(["help","?","Помощь","Все возможности твоего музыкального клуба."]));
document.addEventListener("click",event=>{
  const button=event.target.closest("button[data-section]");
  if(button){showSection(button.dataset.section);return;}
  const link=event.target.closest("a[href]");if(!link||event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
  const url=new URL(link.href,location.href);
  if(link.closest("#main")&&url.origin===location.origin&&url.pathname==="/games"){event.preventDefault();showSection("games");return;}
  if(url.origin===location.origin&&url.pathname.startsWith("/games/")){const game=games.find(g=>"/games/"+g.id===url.pathname);if(game){event.preventDefault();void openGame(game);}return;}
  if(url.protocol==="https:"&&url.origin!==location.origin){event.preventDefault();openLink(url.href);}
});
window.addEventListener("online",()=>{if(!authenticated)void boot();else notice("");});
window.addEventListener("offline",()=>notice("Нет подключения. Твои сохранённые результаты не потеряются."));
window.addEventListener("pagehide",()=>{clearGame();for(const value of blobs.values())URL.revokeObjectURL(value);blobs.clear();},{once:true});

async function boot(){
  const params=new URLSearchParams(location.search),requested=activity(params.get("activity"));
  const direct=games.find(game=>location.pathname.replace(/\/$/,"")==="/games/"+game.id);
  const requestedSection=location.pathname.replace(/\/$/,"")==="/games"?"games":requested&&catalog.social.includes(requested)?"club":"home";
  if(!tg?.initData){
    $("account-status").textContent="Предпросмотр";
    showSection(direct?"games":requestedSection);
    if(requested){showSection(catalog.social.includes(requested)?"club":"activities");const card=document.querySelector('[data-activity="'+requested[0]+'"]');card?.classList.add("linked-activity");card?.focus({preventScroll:true});card?.scrollIntoView({block:"center"});}
    notice("Предпросмотр. Для активностей и игр открой мини-приложение в Telegram: @dsipsmule_bot.");
    return;
  }
  try{
    data=await(await api("/api/bootstrap")).json();authenticated=true;
    const firstName=String(data.user.first_name||"Ведьмак");
    $("greeting").textContent=firstName+", выбирай контракт, играй и будь частью сквада.";
    $("avatar").textContent=firstName.slice(0,1).toUpperCase();
    $("account-status").replaceChildren(node("i",""),document.createTextNode("Telegram"));
    $("account-status").classList.add("is-connected");
    showSection(requestedSection);updateResume();
    if(direct)await openGame(direct);
    else if(requested)await openItem(requested);
    else if(data.state||data.playing||data.guessing)resumeActivity();
  }catch(error){$("account-status").textContent="Вход не подтверждён";notice(error.message);}
}
void boot();
