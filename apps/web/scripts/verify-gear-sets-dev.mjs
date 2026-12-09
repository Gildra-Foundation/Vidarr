// One DEV search per equipment state. Never persist authentication or imported profiles.
import {expectedDps} from "./gear-dps-expectation.mjs";
import assert from "node:assert/strict";
import {mkdirSync,readFileSync,writeFileSync} from "node:fs";
import {join} from "node:path";
import {gunzipSync} from "node:zlib";
import {chromium} from "playwright";

const output=process.argv[2];
const hunter=process.argv.includes("--hunter");
const armor=process.argv.includes("--armor");
const changes=process.argv.includes("--transitions");
const conditional=process.argv.includes("--conditional-slots");
const mobs=process.argv.includes("--creatures");
const mainhand=process.argv.includes("--mainhand-events");
const opposite=process.argv.includes("--opposite");
const stationary=opposite||process.argv.includes("--stationary");
const trueaim=process.argv.includes("--trueaim");
const dire=process.argv.includes("--dire-offhand");
const stoneflower=process.argv.includes("--stoneflower");
const ironweave=process.argv.includes("--ironweave");
const expertise=process.argv.includes("--expertise");
const skillItems=process.argv.includes("--skill-items");
const loksey=process.argv.includes("--loksey");
const dalrend=process.argv.includes("--dalrend");
const silksand=process.argv.includes("--silksand");
const justice=process.argv.includes("--justice");
const additional=process.argv.includes("--utility-extra");
const utility=additional||process.argv.includes("--utility");
const highland=process.argv.includes("--highland");
const piercing=process.argv.includes("--piercing");
const shieldPool=process.argv.includes("--shield-pool");
const murloc=process.argv.includes("--murloc-eye");
const useItem=process.argv.includes("--equipped-use");
const batch=useItem||murloc||process.argv.includes("--batch-effects");
const defense=process.argv.includes("--defensive-pools");
const crowd=process.argv.includes("--crowd-control");
const gloves=process.argv.includes("--dire-gloves");
const lash=process.argv.includes("--flame-lash");
const eye=process.argv.includes("--smolderweb");
const bones=process.argv.includes("--behemoth");
const vigilance=process.argv.includes("--vigilance");
const axes=process.argv.includes("--rogue-axes");
const rod=process.argv.includes("--rod-pool");
const cord=process.argv.includes("--slither-cord");
const totem=process.argv.includes("--totem");
const wand=process.argv.includes("--white-obsidian");
const passive=cord||totem||wand||process.argv.includes("--passive-ranged");
const hands=gloves||lash||eye||bones||vigilance||axes||rod||shieldPool||passive||conditional||process.argv.includes("--last-slots");
const area=process.argv.includes("--area-sets");
const uldaman=process.argv.includes("--uldaman");
assert([batch,defense,crowd,mainhand,stationary,trueaim,dire,stoneflower,ironweave,expertise,skillItems,loksey,dalrend,silksand,justice,utility,highland,piercing,hunter,armor,changes,mobs,hands,uldaman,area].filter(Boolean).length<=1,"Select one control group");
const prefix=useItem?"forever-equipped":murloc?"forever-murloc-eye":batch?"forever-batch-effects":defense?"forever-defense-pools":crowd?"forever-crowd":gloves?"forever-gloves":lash?"forever-lash":eye?"forever-smolderweb":bones?"forever-behemoth":vigilance?"forever-vigilance":axes?"forever-axes":rod?"forever-rod":cord?"forever-cord":totem?"forever-relic":shieldPool?"forever-offhand":wand?"forever-wand":mainhand?"forever-mainhand":stationary?"forever-stationary":trueaim?"forever-trueaim":dire?"forever-dire-offhand":stoneflower?"forever-stoneflower":ironweave?"forever-ironweave":expertise?"forever-expertise":skillItems?"forever-skills":loksey?"forever-loksey":dalrend?"forever-dalrend":silksand?"forever-silksand":justice?"forever-justice":additional?"forever-utility-extra":utility?"forever-utility":highland?"forever-highland":piercing?"forever-piercing":passive?"forever-passive-ranged":area?"forever-area-sets":conditional?"forever-creature-slots":uldaman?"forever-uldaman":hands?"forever-hands":mobs?"forever-mob":changes?"forever-threshold":armor?"forever-armor-ui":hunter?"forever-hunter":"forever-set";
const inspectStats=batch||defense||crowd||gloves||lash||eye||bones||vigilance||axes||rod||shieldPool||mainhand||stationary||trueaim||dire||stoneflower||ironweave||expertise||skillItems||loksey||dalrend||silksand||justice||utility||highland||piercing||passive;
const inspectSource=inspectStats||hands||uldaman||area;
const controls=useItem ? [
  {state:"circle",spec:"warrior-fury",location:"blackrock-depths",item:11729,old:11808,slot:"head",index:0,
    npc:9032,bossRu:"Хедрум Ползун",scored:5},
] : murloc ? [
  {state:"murloc",spec:"mage-fire",location:"blackfathom-deeps",item:273840,slot:"trinket2",index:13,
    npc:6243,bossRu:"Гелихаст",scored:2},
] : batch ? [
  {state:"crown",spec:"hunter-marksmanship",location:"the-drowned-city",item:274609,slot:"head",index:0,scored:2},
  {state:"emblem",spec:"mage-fire",location:"blackrock-spire",item:22268,slot:"trinket2",index:13,
    npc:10363,bossRu:"Генерал Драккисат",scored:5},
] : defense ? [
  {state:"armor",spec:"warrior-fury",location:"blackfathom-deeps",item:6907,slot:"chest",index:4,scored:2},
  {state:"olaf",spec:"warrior-fury",location:"uldaman",race:"RaceOrc",item:9401,slot:"off_hand",index:15,
    npc:6906,bossRu:"Бейлог",scored:4},
] : crowd ? [
  {state:"ring",spec:"rogue-combat",location:"the-stockade",item:273820,slot:"finger2",index:11,scored:3},
  {state:"theka",spec:"mage-fire",location:"zul-farrak",item:274641,npc:7272,
    bossRu:"Тека Мученик",slot:"trinket2",index:13,scored:2},
] : gloves ? [
  {state:"accuracy",spec:"warrior-fury",location:"dire-maul",item:18349,npc:11488,
    bossRu:"Иллиана Воронья Ольха",slot:"hands",index:6,scored:9},
] : lash ? [
  {state:"heart",spec:"rogue-combat",location:"blackrock-spire",item:22321,npc:9568,
    bossRu:"Властитель Змейталак",slot:"trinket2",index:13,scored:5},
] : eye ? [
  {state:"eye",spec:"warrior-fury",location:"blackrock-spire",item:13213,npc:10596,
    bossRu:"Мать Дымная Паутина",slot:"trinket2",index:13,scored:4},
] : bones ? ["rogue-combat","warrior-fury"].map(spec=>({
  state:spec,spec,location:"blackmaw-hold",item:280065,npc:247207,bossRu:"Blackmaw Behemoth",
  slot:"trinket2",index:13,scored:5,declined:spec==="warrior-fury",
})) : vigilance ? [
  {state:"charm",spec:"rogue-combat",location:"dire-maul",item:18370,npc:11496,
    bossRu:"Бессмер'тер",slot:"trinket2",index:13,scored:3},
] : axes ? [
  {state:"main",spec:"rogue-combat",location:"hall-of-thanes",item:270256,npc:261319,
    bossRu:"Дурген Горемолот",slot:"main_hand",index:14,scored:2,old:271095},
  {state:"off",spec:"rogue-combat",location:"razorfen-kraul",item:6692,npc:4421,
    bossRu:"Чарлга Остробок",slot:"off_hand",index:15,scored:3,old:5196},
] : rod ? [
  {state:"prince",spec:"rogue-combat",location:"dire-maul",item:18376,npc:11486,
    bossRu:"Принц Тортелдрин",slot:"main_hand",index:14,scored:9,declined:true},
] : cord ? [
  {state:"cord",spec:"mage-fire",location:"wailing-caverns",item:273089,npc:3670,
    bossRu:"Лорд Питонас",slot:"waist",index:7,scored:2},
] : totem ? [
  {state:"totem",spec:"shaman-elemental",location:"blackrock-depths",item:22395,npc:9938,
    bossRu:"Магмус",slot:"relic",index:16,scored:2},
] : shieldPool ? [
  {state:"scarlet",spec:"warrior-fury",location:"scarlet-monastery",item:7683,npc:3983,
    bossRu:"Дознаватель Вишас",slot:"off_hand",index:15,scored:6},
] : wand ? [
  {state:"wand",spec:"mage-fire",location:"uldaman",item:274425,npc:7023,bossRu:"Обсидиановый часовой",
    slot:"ranged",index:16,scored:2},
] : mainhand ? [
  {state:"paired",spec:"hunter-marksmanship",location:"zul-farrak",index:14,slot:"main_hand",
    old:6220,item:9478,npc:7267,bossRu:"Вождь Укорз Песчаная Плешь",scored:5},
] : stationary ? [
  {state:"smelting",spec:"hunter-marksmanship",location:"the-deadmines",index:8,slot:"legs",
    item:5199,npc:1763,bossRu:"Гилнид",scored:3},
  {state:"revival",spec:"mage-fire",location:"scarlet-monastery",index:0,slot:"head",
    item:7720,npc:3977,bossRu:"Верховный инквизитор Вайтмейн",scored:3},
] : trueaim ? [
  {state:"hunter",spec:"hunter-marksmanship",item:13255,npc:9236,bossRu:"Темная охотница Вос'гаджин"},
  {state:"shaman",spec:"shaman-elemental",item:13253,npc:9736,bossRu:"Интендант Зигрис"},
].map(r=>({...r,location:"blackrock-spire",index:6,slot:"hands",scored:8})) : dire ? [
  {state:"hunter",creature:"Dragonkin"},
  {state:"elemental",creature:"Elemental"},
].map(r=>({...r,spec:"hunter-marksmanship",location:"dire-maul",index:15,slot:"off_hand",item:18310,other:6220,
  npc:11492,bossRu:"Алззин Перевертень",scored:6})) : stoneflower ? [
  {state:"druid",spec:"druid-balance",scored:8},
  {state:"priest",spec:"priest-shadow",scored:6},
].map(r=>({...r,location:"dire-maul",index:14,slot:"main_hand",item:18353,old:6220,npc:11489,bossRu:"Тендрис Криводрев"})) : ironweave ? [
  {state:"lost4",index:9,slot:"feet",item:22247,old:22311,npc:10429,bossRu:"Вождь Ренд Чернорук",scored:4,declined:true},
  {state:"wrist",index:5,slot:"wrist",item:12626,npc:9236,bossRu:"Темная охотница Вос'гаджин",scored:3},
].map(r=>({...r,spec:"mage-fire",location:"blackrock-spire"})) : expertise ? [
  {state:"hold",location:"blackmaw-hold",item:280056,npc:247206,bossRu:"Impaan the Imprisoner",scored:4},
  {state:"spire",location:"blackrock-spire",item:22335,npc:16042,bossRu:"Лорд Вальтхалак",scored:10},
].map(r=>({...r,spec:"hunter-marksmanship",index:14,slot:"main_hand",old:6220})) : skillItems ? [
  {state:"claws",spec:"rogue-combat",index:15,slot:"off_hand",location:"blackmaw-hold",
    item:280068,npc:247209,bossRu:"Elder Shaman Bloodmane",scored:2},
  {state:"grips",spec:"hunter-marksmanship",index:6,slot:"hands",location:"shapers-terrace",
    item:280026,npc:262297,bossRu:"Snowtalon",scored:2},
  {state:"wrap",spec:"rogue-combat",index:4,slot:"chest",location:"shapers-terrace",
    item:280016,npc:261813,bossRu:"Venomridge",scored:2},
  {state:"trickster",spec:"hunter-marksmanship",index:8,slot:"legs",location:"maraudon",
    item:17754,npc:12236,bossRu:"Лорд Злоязыкий",scored:3},
  {state:"oilskin",spec:"rogue-combat",index:8,slot:"legs",location:"uldaman",
    item:9414,npc:4854,bossRu:"Гримлок",scored:4},
  {state:"alternative",spec:"rogue-combat",index:7,slot:"waist",location:"dire-maul",
    item:18451,npc:[14321,14323,14326],bossRu:["Стражник Фенгус","Стражник Слип'кик","Стражник Мол'дар"],scored:5,declined:true},
  {state:"sash",spec:"hunter-marksmanship",index:7,slot:"waist",location:"blackrock-depths",
    item:22207,npc:9019,bossRu:"Император Дагран Тауриссан",scored:7},
] : loksey ? ["rogue-combat","warrior-fury"].flatMap(spec=>[
  {spec,creature:"Beast",item:274292,npc:3974,bossRu:"Псарь Локси"},
  {spec,creature:"Dragonkin",item:274293,npc:6487,bossRu:"Чародей Доан",declined:true},
].map(r=>({...r,state:spec+"-"+r.creature,index:16,slot:"ranged",location:"scarlet-monastery",scored:3}))) : dalrend ? [
  {state:"finish",spec:"warrior-fury",index:14,slot:"main_hand",old:5191,location:"blackrock-spire",
    item:12940,npc:10429,bossRu:"Вождь Ренд Чернорук",scored:6},
] : silksand ? [
  {state:"held",spec:"mage-fire",index:15,slot:"off_hand",other:22383,location:"zul-farrak",
    item:15964,npc:7272,bossRu:"Тека Мученик",scored:2},
] : justice ? [
  {state:"fury-empty",spec:"warrior-fury",index:12},
  {state:"combat-empty",spec:"rogue-combat",index:12},
  {state:"ret-empty",spec:"paladin-retribution",index:13},
  {state:"fury-swap",spec:"warrior-fury",index:13,old:273298},
  {state:"ret-swap",spec:"paladin-retribution",index:12,old:274615},
].map(r=>({...r,slot:r.index===12?"trinket1":"trinket2",location:"blackrock-depths",
  item:11815,npc:9019,bossRu:"Император Дагран Тауриссан",scored:5})) : additional ? [
  {state:"seal",spec:"warrior-fury",index:10,slot:"finger1",location:"shadowfang-keep",item:6321,npc:3887,bossRu:"Барон Сребролен"},
  {state:"seal-ret",spec:"paladin-retribution",index:10,slot:"finger1",location:"shadowfang-keep",item:6321,npc:3887,bossRu:"Барон Сребролен"},
  {state:"spirit",spec:"priest-shadow",index:10,slot:"finger1",location:"razorfen-kraul",item:6693,npc:4421,bossRu:"Чарлга Остробок"},
  {state:"treads",spec:"paladin-retribution",index:9,slot:"feet",location:"blackfathom-deeps",item:273842,npc:12902,bossRu:"Лоргус Джетт"},
  {state:"treads-fury",spec:"warrior-fury",index:9,slot:"feet",location:"blackfathom-deeps",item:273842,npc:12902,bossRu:"Лоргус Джетт"},
].map(r=>({...r,scored:2})) : utility ? [
  {state:"shoulder",spec:"mage-fire",index:2,slot:"shoulders",location:"shadowfang-keep",item:3748,npc:3927,bossRu:"Командир воргенов Нандос"},
  {state:"neck",spec:"mage-fire",index:1,slot:"neck",location:"shadowfang-keep",item:273457,npc:3914,bossRu:"Ретилгор"},
  {state:"belt",spec:"rogue-combat",index:7,slot:"waist",location:"gnomeregan",item:274042,npc:7361,bossRu:"Грязнюк"},
  {state:"plate",spec:"paladin-retribution",index:7,slot:"waist",location:"gnomeregan",item:274042,npc:7361,bossRu:"Грязнюк"},
].map(r=>({...r,scored:2})) : highland ? [
  {spec:"warrior-fury",item:14660},
  {spec:"paladin-retribution",item:274638},
].flatMap(r=>[0,5254].map(old=>({...r,old,state:r.spec.split("-")[0]+(old?"-worn":"-empty"),
  index:2,slot:"shoulders",location:"zul-farrak",npc:7272,bossRu:"Тека Мученик",scored:5}))) : piercing ? [
  {state:"ring",spec:"mage-fire",index:10,slot:"finger1",location:"scarlet-monastery",item:274295,npc:3975,bossRu:"Герод"},
  {state:"robe",spec:"mage-fire",index:4,slot:"chest",location:"sunken-temple",item:10806,npc:5710,bossRu:"Джаммал'ан Пророк"},
  {state:"below",spec:"mage-fire",index:4,slot:"chest",location:"blackrock-depths",item:11924,npc:9019,bossRu:"Император Дагран Тауриссан"},
  {state:"shadow",spec:"priest-shadow",index:10,slot:"finger1",location:"scarlet-monastery",item:274295,npc:3975,bossRu:"Герод"},
].map(r=>({...r,scored:2})) : passive ? [
  {state:"mage",spec:"mage-fire",location:"scholomance",item:13938,npc:1853,bossRu:"Темный магистр Гандлинг"},
  {state:"rogue",spec:"rogue-combat",location:"the-deadmines",item:285292,npc:642,bossRu:"Крошшер Снида"},
  {state:"warrior",spec:"warrior-fury",location:"razorfen-kraul",item:274160,npc:4422,bossRu:"Агателос Свирепый"},
  {state:"armor",spec:"rogue-combat",location:"razorfen-kraul",item:274160,npc:4422,bossRu:"Агателос Свирепый",declined:true},
].map(r=>({...r,slot:"ranged",index:16,scored:2})) : area ? [false,true].map(pair=>({
  spec:"warrior-fury",index:0,location:"kroldok-stronghold",item:275006,slot:"head",
  bossRu:"Nar'gurk",npc:258964,scored:2,companion:pair?275005:null,declined:pair,state:pair?"pair":"single",
})) : uldaman ? [15,16].flatMap(index=>["RaceOrc","RaceHuman"].map(race=>({
  spec:"warrior-fury",index,race,location:"uldaman",state:race+"-"+index,
  item:index===15?9401:9400,slot:index===15?"off_hand":"ranged",bossRu:"Бейлог",npc:6906,
  scored:race==="RaceOrc"?(index===15?4:3):(index===15?1:2),
}))) : hands ? JSON.parse(readFileSync(new URL(conditional?"../../../scripts/fixtures/forever-creature-slots.json":"../../../scripts/fixtures/forever-last-slots.json",import.meta.url))) : mobs ? [
  ["paladin-retribution",3,"Beast"],["paladin-retribution",3,"Dragonkin"],
  ["hunter-marksmanship",6,"Beast"],["paladin-retribution",6,"Beast"],
  ["rogue-combat",6,"Beast"],["rogue-combat",6,"Dragonkin"],
].map(([spec,index,creature])=>({
  spec,index,creature,location:index===3?"shadowfang-keep":"scarlet-monastery",
  item:index===3?6314:7756,slot:index===3?"back":"hands",declined:spec==="hunter-marksmanship",
  state:[spec,index,creature].join("-"),
})) : changes
  ? ["dire-maul","stratholme"].map((location,i)=>({
      spec:"hunter-marksmanship",index:8,location,item:i?16678:18524,slot:"legs",companion:6473,
      declined:true,state:i?"exchange":"loss",
    }))
  : armor
  ? ["warrior-fury","rogue-combat"].map(spec=>({
      spec,index:3,location:"scholomance",item:18689,slot:"back",
      declined:spec==="rogue-combat",state:spec,
    }))
  : [false,true].map(pair=>({
      ...(hunter
        ? {spec:"hunter-marksmanship",index:8,location:"wailing-caverns",item:10410,slot:"legs"}
        : {spec:"mage-fire",index:5,location:"scholomance",item:14629,slot:"wrist"}),
      companion:pair?(hunter?6473:14626):null,declined:pair,state:pair?"pair":"single",
    }));
assert(output,"Specify an output directory");
mkdirSync(output,{recursive:true});
const host="https://dev.wowarcana.com",endpoint=host+"/api/wow/forever/auction";
const file=new URL("../../../scripts/forever-auction/reference/controls.json.gz",import.meta.url);
const browser=await chromium.launch();
const reports=[];
try {
  for(const {spec,index,location,item,slot,companion,declined,state,creature,old,other,bossRu,npc,scored,race} of controls){
    const context=await browser.newContext({reducedMotion:"reduce"}),api=context.request;
    const profile=JSON.parse(gunzipSync(readFileSync(file)))[spec];
    // Match market_jobs.demos including the profession required by Robe of the Archmage.
    if(spec==="mage-fire")Object.assign(profile.raid.parties[0].players[0],{profession1:"Engineering",profession2:"Tailoring"});
    if(dire||loksey||mobs||conditional)profile.encounter.targets[0].mobType="MobType"+creature;
    if(uldaman||(defense&&race))profile.raid.parties[0].players[0].race=race;
    const gear=profile.raid.parties[0].players[0].equipment.items;
    gear[index]=changes?{id:10410}:old?{id:old}:{};
    if(ironweave&&state==="lost4"){
      gear[0]={id:22302};
      gear[5]={id:22313};
      gear[8]={id:22303};
    }
    if(mainhand)gear[15]={id:18463};
    if(dalrend)gear[15]={id:12939};
    if(other)gear[14]={id:other};
    if(state==="exchange"){
      gear[5]={id:16681};
      gear[7]={id:16680};
    }
    if(companion)gear[4]={id:companion};
    const options=await (await api.get(endpoint)).json();
    assert(!options.signedIn&&!options.latest&&!options.saved.length);
    const post=await api.post(endpoint,{headers:{Origin:host},
      data:{profile,source:"loot",mode:"full",slots:[index],locations:[location]}});
    assert.equal(post.status(),202,post.ok()?undefined:(await post.json()).error);
    const {id}=await post.json(),query=endpoint+"?id="+encodeURIComponent(id);
    const guest=await browser.newContext();
    assert((await guest.request.get(endpoint)).ok());
    assert.equal((await guest.request.get(query)).status(),404);
    await guest.close();
    let job;
    const deadline=Date.now()+600000;
    do{
      const reply=await api.get(query);
      assert(reply.ok());
      job=await reply.json();
      if(job.state==="done")break;
      assert(["queued","running"].includes(job.state));
      await new Promise(resolve=>setTimeout(resolve,2000));
    }while(Date.now()<deadline);
    assert.equal(job.state,"done");
    assert.deepEqual(job.slots,[index]);
    assert.deepEqual(job.locations,[location]);
    assert.equal(job.source,"loot");
    const noGain=(batch&&state==="crown")||(uldaman&&race==="RaceHuman")||(crowd&&state==="ring")||(defense&&state==="armor");
    assert(job.domainExhausted);
    if(noGain){
      assert.deepEqual(job.bestDps.changes,[]);
      assert.equal(job.bestDps.gain,0);
      assert.equal(job.native,undefined);
      assert.equal(job.scored,scored);
    }else{
      assert.equal(job.bestDps.changes.length,1);
      assert.deepEqual(job.bestDps.changes[0].item,{id:item});
      assert.deepEqual(job.bestDps.changes[0].oldItem,changes?{id:10410}:old?{id:old}:{});
      if(inspectSource){
        assert.equal(job.scored,scored);
        assert.deepEqual(job.bestDps.changes[0].sources.map(s=>s.npcId),[npc].flat());
      }
      if(declined)assert.deepEqual(job.native,{unsupported:true});
      else assert.deepEqual(job.native.changes,{[slot]:item});
      if(batch){
        assert.equal(job.simulationFights,750*scored);
        if(useItem){
          assert.equal(job.native.equippedItem,old);
          assert.equal(job.native.onUseExcluded,true);
          assert.deepEqual(job.native.unmodeledUtilitySpells,[17447]);
          assert.equal(job.native.baseline,276.98221544650914);
        }else if(murloc){
          assert.equal(job.effectRevision,"25715669b6084b513abc518950a487d22ebcf9bd");
          assert.equal(job.native.unmodeledUtilitySpells,undefined);
        }else{
          assert.equal(job.native.targetType,3);
          assert.equal(job.native.bonusActive,true);
        }
        assert.deepEqual(job.native.emptySlots,useItem?[]:["trinket2"]);
        assert(job.native.gain>1.96*job.native.standardError);
        assert(job.bestDps.gain>1.96*job.bestDps.gainStandardError);
      }
      if(gloves){
        assert.equal(job.visited,9);
        assert.equal(job.simulationFights,6750);
        assert.equal(job.domainExhausted,true);
        assert.deepEqual(job.native.emptySlots,["hands"]);
        assert(job.native.gain>1.96*job.native.standardError);
      }
      if(lash){
        assert.equal(job.visited,6);
        assert.equal(job.simulationFights,3750);
        assert.equal(job.domainExhausted,true);
        assert.deepEqual(job.native.emptySlots,["trinket2"]);
        assert(job.native.gain>1.96*job.native.standardError);
        assert.deepEqual(job.native.controlLimitations.effects,[]);
      }
      if(eye){
        assert.equal(job.visited,5);
        assert.equal(job.simulationFights,3000);
        assert.equal(job.domainExhausted,true);
        assert.deepEqual(job.native.emptySlots,["trinket2"]);
        assert.deepEqual(job.native.unmodeledUtilitySpells,[1308917]);
      }
      if(bones){
        assert.equal(job.visited,6);
        assert.equal(job.simulationFights,3750);
        assert.equal(job.domainExhausted,true);
        if(!declined){
          assert.deepEqual(job.native.emptySlots,["trinket2"]);
          assert.equal(job.native.noIncomingMelee,true);
          assert.deepEqual(job.native.unmodeledUtilitySpells,[1315849]);
        }
      }
      if(vigilance){
        assert.equal(job.visited,4);
        assert.equal(job.simulationFights,2250);
        assert.deepEqual(job.native.emptySlots,["trinket2"]);
        assert.equal(job.native.noIncomingMelee,true);
        assert(job.native.gain>1.96*job.native.standardError);
      }
      if(axes){
        assert.equal(job.visited,scored+1);
        assert.equal(job.simulationFights,750*scored);
        assert.equal(job.domainExhausted,true);
        assert.deepEqual(job.native.emptySlots,[]);
        assert(job.bestDps.gain>1.96*job.bestDps.gainStandardError);
        assert(job.native.gain < -1.96*job.native.standardError);
      }
      if(rod){
        assert.equal(job.visited,10);
        assert.equal(job.simulationFights,6750);
        assert.equal(job.domainExhausted,true);
      }
      if(shieldPool){
        assert.equal(job.visited,7);
        assert.equal(job.simulationFights,4500);
        assert.deepEqual(job.native.emptySlots,["off_hand"]);
      }
      if(cord){
        assert.deepEqual(job.native.emptySlots,["waist"]);
        assert.deepEqual(job.native.unmodeledUtilitySpells,[1291758]);
        assert.equal(job.simulationFights,1500);
        assert(job.bestDps.gain>1.96*job.bestDps.gainStandardError);
      }
      if(totem){
        assert.deepEqual(job.native.emptySlots,["relic"]);
        assert(job.native.gain>3*job.native.standardError);
        assert.equal(job.simulationFights,1500);
        assert.equal(job.effectRevision,"9d41fb062cec6ed1998a20ab24d83f02e7c7772e");
      }
      if(wand){
        assert.equal(job.native.noRangedAttacks,true);
        assert.deepEqual(job.native.emptySlots,["ranged"]);
        assert(job.native.gain>1.96*job.native.standardError);
        assert.equal(job.simulationFights,1500);
      }
      if(uldaman||defense)assert.equal(job.native.preset,"warrior-fury-orc-control");
    }
    const effect=job.setEffects?.bestDps;
    const incomplete=ironweave&&state==="lost4";
    assert.equal(Boolean(effect),incomplete||dalrend||Boolean(companion));
    if(incomplete)assert.deepEqual(effect,{unavailable:true});
    else if(effect){
      assert(!effect.unavailable&&effect.iterations===750);
      assert(Math.abs(effect.gain+effect.withoutGain-job.bestDps.gain)<1e-8);
      assert.deepEqual(effect.lost.map(b=>[b.id,b.count]),changes?[[162,2]]:[]);
      assert.deepEqual(effect.gained.map(b=>[b.id,b.count]),changes?(state==="exchange"?[[186,3]]:[]):[[dalrend?41:area?2135:hunter?162:122,2]]);
    }
    const rows=[];
    for(const lang of ["ru","en"])for(const width of [390,1440]){
      const page=await context.newPage(),errors=[];
      page.on("pageerror",error=>errors.push(error.message));
      await page.setViewportSize({width,height:width===390?844:960});
      await page.goto(host+(lang==="ru"?"/ru":"")+"/wow/forever/auction",{waitUntil:"domcontentloaded"});
      if(!rows.length)await page.getByRole("button",{name:"Отклонить"}).click({timeout:15000});
      const result=page.locator("#auction-results"),view=result.locator('[data-native-check="dps"]');
      if(noGain){
        const line=lang==="ru"?"В проверенных сборках прирост DPS не подтверждён.":"No confirmed DPS gain in the tested loadouts.";
        await result.getByText(line,{exact:true}).waitFor({timeout:30000});
        await page.evaluate(()=>document.fonts.ready);
        assert.equal(await view.count(),0);
        const text=await result.innerText();
        if(uldaman)assert(!text.includes("Бейлог")&&!text.includes("Baelog"));
        if(batch||crowd||defense)assert.equal(await result.locator("article [role=img] img").count(),0);
        const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
        assert.equal(overflow,0);
        assert.equal(await result.evaluate(el=>el.scrollWidth-el.clientWidth),0);
        await result.screenshot({path:join(output,prefix+"-"+state+"-"+lang+"-"+width+".png")});
        assert.deepEqual(errors,[]);
        rows.push({lang,width,overflow,errors,line});
        await page.close();
        continue;
      }
      await view.waitFor({timeout:30000});
      if(inspectStats){
        const icons=result.locator("article [role=img] img");
        await icons.first().waitFor();
        assert.equal(await icons.count(),old?2:1);
        for(const icon of await icons.all()){
          await icon.evaluate(img=>img.decode());
          assert(await icon.evaluate(img=>img.naturalWidth>0));
        }
      }
      assert.equal(await view.getAttribute("open"),null);
      const heading=await view.locator("summary").innerText();
      const loss=!job.native.unsupported&&job.bestDps.gain>1.96*job.bestDps.gainStandardError
        &&job.native.gain < -1.96*job.native.standardError;
      assert.equal(heading,loss
        ? (lang==="ru"?"В примере ForeverSims DPS ниже":"DPS drops in the ForeverSims preset")
        : (lang==="ru"?"Проверка на примере ForeverSims":"ForeverSims preset check"));
      let summary;
      if(opposite||mainhand||axes){
        assert.equal(loss,axes||mainhand||state==="smelting");
        summary=heading;
        await result.screenshot({path:join(output,prefix+"-"+state+"-"+lang+"-"+width+"-closed.png")});
      }
      await view.locator("summary").press("Enter");
      const content=await view.innerText(),fmt=n=>n.toLocaleString(lang,{maximumFractionDigits:2});
      const n=job.native;
      const line=declined?(lang==="ru"?"На этом примере замену воспроизвести нельзя.":"This preset cannot reproduce the swap."):
        fmt(n.baseline)+" → "+fmt(n.dps)+" DPS · Δ "+expectedDps(n.gain,lang)+" ± "+expectedDps(n.standardError,lang);
      assert(content.includes(line));
      let primaryError;
      if(inspectStats){
        const error=job.bestDps.gainStandardError;
        primaryError="± "+expectedDps(error,lang);
        assert.equal(await result.locator("article p span[title]").first().innerText(),primaryError);
        if(["rogue","warrior"].includes(state)){
          const exact=state==="rogue"?["0.0017","0.0018"]:["0.0035","0.0031"];
          const [player,native]=exact.map(v=>lang==="ru"?v.replace(".",","):v);
          assert.equal(primaryError,"± "+player);
          assert(line.endsWith("± "+native));
        }
      }
      let profileLabel,profileCaveat,utilityNote;
      if(!declined){
        assert(!content.includes(n.preset));
        if(batch||crowd||axes||mainhand||stationary||trueaim||dire||stoneflower||ironweave||expertise||skillItems||loksey||highland||utility||justice||silksand||dalrend){
          if(stoneflower){
            assert.equal(n.unmodeledHealthPer5,18);
            assert(n.gain<0);
            const note=result.locator('[data-item-regen="next"]');
            assert(await note.isVisible());
            utilityNote=await note.innerText();
            assert(utilityNote.includes(lang==="ru"?"Расчёт DPS не учитывает восстановление здоровья.":"DPS excludes health regeneration."));
          }
          if(dalrend)assert(n.gain<0 && effect.gain>0);
          profileCaveat=lang==="ru"?"У примера своя экипировка и ротация. Часть эффектов может не учитываться.":
            "This preset uses its own gear and rotation. Some effects may be missing.";
          if(crowd){
            assert.equal(n.noIncomingMelee,true);
            assert.deepEqual(n.emptySlots,["trinket2"]);
            profileCaveat=lang==="ru"?"У примера своя экипировка и ротация. Персонаж не получает ударов в ближнем бою, поэтому эффекты от входящих ударов и блокирования не срабатывают.":
              "This preset uses its own gear and rotation. The character takes no melee hits, so effects triggered by hits taken or blocks are inactive.";
          }
          assert(content.includes(profileCaveat));
          if(highland)assert.equal(n.gain<0,Boolean(old));
          if(mainhand){
            assert.equal(n.noMeleeAttacks,true);
            assert.equal(n.gain < -1.96*n.standardError,true);
            assert.equal(job.visited,9);
            assert.equal(Number(job.domainSize),9);
            assert.equal(job.simulationFights,3750);
          }
          if(stationary||crowd){
            assert.deepEqual(n.unmodeledUtilitySpells,crowd?[1294617]:item===5199?[1291915]:[1293540]);
            const note=result.locator('[data-item-effects="next"]');
            assert(await note.isVisible());
            utilityNote=await note.innerText();
            assert(utilityNote.includes(lang==="ru"?"новой вещи":"new item"));
          }
          if(utility){
            assert.equal(n.unmodeledUtilitySpell,({3748:1292150,273457:1292222,274042:1293068,6321:1292121,6693:1293199,273842:1292683})[item]);
            const note=result.locator('[data-item-effects="next"]');
            assert(await note.isVisible());
            utilityNote=await note.innerText();
            assert.equal(utilityNote,lang==="ru"?"В расчёте DPS мог не учитываться эффект новой вещи.":
              "The DPS calculation may miss an effect on the new item.");
          }
          assert(job.bestDps.gain>0);
        }
        profileLabel=await view.locator("[data-native-profile]").innerText();
        assert(profileLabel.includes("750")&&profileLabel.includes("120")&&!profileLabel.startsWith("ForeverSims"));
      }else{
        assert.equal(await view.locator("[data-native-profile]").count(),0);
      }
      if(uldaman||defense){
        assert(content.includes(lang==="ru"?"Воин-орк, неистовство":"Orc fury warrior"));
        assert(!content.includes("warrior-fury-orc-control"));
      }
      assert.equal(content.includes("DPS · Δ"),!declined);
      if(loksey){
        const note=result.locator('[data-item-effects="next"]');
        assert.equal(await note.count(),declined?1:0);
        if(declined){
          assert(await note.isVisible());
          utilityNote=await note.innerText();
          assert.equal(utilityNote,lang==="ru"?"В расчёте DPS мог не учитываться эффект новой вещи.":
            "The DPS calculation may miss an effect on the new item.");
        }
      }
      let bonus;
      if(useItem){
        const note=result.locator('[data-item-effects="old"]');
        assert(await note.isVisible());
        utilityNote=await note.innerText();
        assert.equal(utilityNote,lang==="ru"?"DPS без эффекта от использования надетой вещи.":
          "DPS excludes the equipped item’s on-use effect.");
      }else if(murloc){
        assert.equal(await result.locator("[data-item-effects]").count(),0);
        assert.equal(await view.locator("[data-creature-bonus]").count(),0);
      }else if(batch){
        bonus=await view.locator("[data-creature-bonus]").innerText();
        assert.equal(bonus,lang==="ru"?"Дракон · Бонус предмета действует против этой цели":
          "Dragonkin · Item bonus active against this target");
      }
      if(dire||loksey||mobs||conditional){
        const label=view.locator("[data-creature-bonus]");
        assert.equal(await label.count(),declined?0:1);
        if(!declined){
          const active=creature!=="Dragonkin";
          assert.equal(n.targetType,active?(dire?4:conditional?6:1):3);
          assert.equal(n.bonusActive,active);
          bonus=await label.innerText();
          assert.equal(bonus,lang==="ru"?
            (active?(dire?"Элементаль":conditional?"Гуманоид":"Зверь")+" · Бонус предмета действует против этой цели":"Дракон · Бонус предмета не действует против этой цели"):
            creature+" · Item bonus "+(active?"active":"inactive")+" against this target");
        }
      }
      const detail=result.locator('[data-set-effect="dps"]');
      const setLines=[];
      assert.equal(await detail.count(),effect&&!incomplete?1:0);
      const unavailable=result.locator("[data-set-unavailable]");
      assert.equal(await unavailable.count(),incomplete?1:0);
      if(incomplete){
        assert(await unavailable.isVisible());
        setLines.push(await unavailable.innerText());
        assert.deepEqual(setLines,[lang==="ru"?"Вклад бонусов посчитать не удалось.":"Set bonus breakdown unavailable."]);
      }else if(effect){
        const ru=lang==="ru",signed=n=>(n>0?"+":"")+expectedDps(n,lang);
        assert.equal(await detail.getAttribute("open"),null);
        const summary=detail.locator("summary");
        await summary.press("Enter");
        const label=Math.abs(effect.gain)<=1.96*effect.standardError
          ? (ru?"В пределах погрешности":"Within margin of error") : signed(effect.gain)+" DPS";
        assert.equal(await summary.innerText(),(ru?"Вклад комплектов":"Set bonuses")+" · "+label);
        const lines=await detail.locator("p").allTextContents();
        assert.deepEqual(lines,[
          ...effect.gained.map(b=>(ru?"Получено":"Gained")+" · "+b.name+" ×"+b.count),
          ...effect.lost.map(b=>(ru?"Потеряно":"Lost")+" · "+b.name+" ×"+b.count),
          (ru?"Без изменения бонусов":"Item change alone")+" · "+signed(effect.withoutGain)+" DPS",
          (ru?"Вклад бонусов уже в итоге":"Bonus effect included in total")+" · "+signed(effect.gain)+" ± "+expectedDps(effect.standardError,lang)+" DPS",
          "WoWSims · 750 "+(ru?"боёв":"fights"),
        ]);
        assert(await detail.evaluate(el=>el.scrollWidth<=el.clientWidth));
        setLines.push(await summary.innerText(),...lines);
      }
      await page.evaluate(()=>document.fonts.ready.then(()=>window.scrollTo({top:0,behavior:"instant"})));
      if(axes&&state==="main"){
        assert((await result.innerText()).includes(lang==="ru"?"Чертоги танов · Дурген Горемолот":"The Hall of Thanes · Durgen Dirgehammer"));
      }
      const bosses=lang==="ru"?inspectSource?[bossRu].flat():mobs?[item===6314?"Командир воргенов Нандос":"Псарь Локси"]:changes?[state==="exchange"?"Барон Ривендер":"Король Гордок"]:armor?["Джандис Баров"]:hunter?["Лорд Кобран"]:["Леди Иллюсия Баров","Лорд Алексей Баров","Инструктор Коварница",
        "Равениан","Сказитель Полкелт","Доктор Теолен Крастинов"]:job.bestDps.changes[0].sources.map(s=>s.boss);
      const text=await result.innerText();
      for(const name of bosses)assert(text.includes(name),name);
      const table=result.locator("table").filter({hasText:lang==="ru"?"Быстрый и полный подбор":"Quick vs. full search"});
      const headings=await table.locator("thead th").allTextContents();
      assert.deepEqual(headings,lang==="ru"?["Режим","Быстрый","Полный"]:["Search","Quick","Full"]);
      const matrix=await table.locator("tbody tr").evaluateAll(rows=>rows.map(r=>Array.from(r.cells).slice(1).map(c=>c.textContent)));
      const scores=[job.quickComparison,job];
      assert.deepEqual(matrix,[scores.map(r=>fmt(r.scored)),scores.map(r=>fmt(r.bestDps.dps)),["0","0"],["—","—"]]);
      const clipped=await table.evaluate(el=>{
        const parent=el.parentElement;
        if(parent.scrollWidth>parent.clientWidth)return true;
        return Array.from(el.querySelectorAll("th, td")).some(cell=>{
          const style=getComputedStyle(cell);
          if(style.overflowWrap==="anywhere"||cell.scrollWidth>cell.clientWidth)return true;
          if(cell.scope==="row")return false;
          const range=document.createRange();
          range.selectNodeContents(cell);
          return range.getClientRects().length!==1;
        });
      });
      assert.equal(clipped,false);
      const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
      assert.equal(overflow,0);
      assert.equal(await view.evaluate(el=>el.scrollWidth-el.clientWidth),0);
      const box=await result.boundingBox();
      assert(box&&box.y>100);
      await page.screenshot({fullPage:true,clip:box,path:join(output,prefix+"-"+state+"-"+lang+"-"+width+".png")});
      assert.deepEqual(errors,[]);
      rows.push({lang,width,overflow,errors,line,summary,bonus,primaryError,profileCaveat,utilityNote,...(inspectSource?{profileLabel}:{}),bosses,headings,matrix,clipped,...(effect?{setLines}:{})});
      await page.close();
    }
    const fields=["source","engine","engineRevision","revision","mode","slots","budgetCopper","baselineDps",
      "bestDps","native","scored","simulationFights","locations","domainExhausted"];
    reports.push({...(effect?{setEffects:job.setEffects}:{}),...(uldaman?{spec,race}:dire||loksey||mobs||conditional?{spec,creature}:armor||changes||hands||inspectStats?{spec}:hunter||area?{spec,companion}:{companion}),foreignGuestHTTP:404,rows,
      ...Object.fromEntries(fields.map(k=>[k,job[k]]))});
    console.log("PASS",state,job.bestDps.gain,job.native?.gain??"unsupported");
    await context.close();
  }
  writeFileSync(join(output,prefix+"-dev.json"),JSON.stringify(reports,null,2)+"\n");
}finally{
  await browser.close();
}
