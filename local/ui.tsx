import "@gildra/atlas-ui/valyro-public-theme.css";
import "@gildra/atlas-ui/valyro-ui/styles/base.css";
import "./atlas-theme.css";
import "./shell.css";
import {useState} from "react";
import {createRoot} from "react-dom/client";
import {ForeverPicker} from "@/components/wow/forever/ForeverPicker";
import {CharacterUpgrades} from "@/components/wow/audit/CharacterUpgrades";

function App({config}){
  const [edition,setEdition]=useState(location.hash==="#forever"||!config.simc?"forever":"retail");
  const [hero,setHero]=useState(config.initial);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const retail=edition==="retail";
  const offline=retail?config.retailLots!=null:config.foreverFile;
  async function load(data){
    setBusy(true);setError("");
    try{
      const response=await fetch("/local/import",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
      const next=await response.json();
      if(!response.ok)throw Error(next.error);
      sessionStorage.setItem("wowarcana:gear-source:"+next.slug,"auction");
      setHero(next);
    }catch(e){setError(e.message)}
    finally{setBusy(false)}
  }
  return <>
    <header className="top"><h1>Vidarr <span>Gear Picker</span></h1>
      <nav>{["retail","forever"].map(v=><a href={"#"+v} key={v} aria-current={v===edition?"page":undefined}
        onClick={()=>setEdition(v)}>{v==="retail"?"Retail":"Forever"}</a>)}</nav>
    </header>
    <div className="status">
      <b>{retail?"SimulationCraft":"WoWSims Forever"}</b>
      {offline?<span>Локальный снимок аукциона{retail?" · лотов "+config.retailLots.toLocaleString("ru"):""}. Цены тестовые.</span>:
        config.live?"Аукцион Battle.net":"Для свежих цен задайте ключи Battle.net в .env.local"}
    </div>
    <div hidden={!retail}>
      {!config.simc?<p>Для Retail соберите SimulationCraft по инструкции в README.</p>:<>
        <details className="import" open={!hero}>
          <summary>{hero?hero.character.name+" · "+hero.character.realm+" · "+hero.character.className+" · "+hero.character.itemLevel+" ilvl":"Импорт персонажа"}</summary>
          <form onSubmit={e=>{e.preventDefault();load(Object.fromEntries(new FormData(e.currentTarget)))}}>
            <label>Регион<select name="region">{["eu","us","kr","tw"].map(v=><option key={v}>{v}</option>)}</select></label>
            <label>Игровой мир<input required name="realm" placeholder="silvermoon" /></label>
            <label>Имя<input required name="name" /></label>
            <button disabled={busy||!config.live}>Загрузить из Battle.net</button>
            <label>Снимок персонажа JSON<input type="file" accept=".json" disabled={busy} onChange={async e=>{
              const file=e.target.files?.[0];if(!file)return;
              try{const data=JSON.parse(await file.text());await load(data.armory?data:{armory:data})}
              catch{setError("Неверный формат JSON")}
            }}/></label>
          </form>
          {hero&&<a href={"/local/export?slug="+encodeURIComponent(hero.slug)}>Сохранить снимок JSON</a>}
          {error&&<p role="alert">{error}</p>}
        </details>
        {hero&&<CharacterUpgrades key={hero.slug+hero.appearance.presetId} snapshot={hero} snapshotKey={hero.appearance.presetId} localePrefix="/ru"/>}
      </>}
    </div>
    <div hidden={retail}>{config.forever?<ForeverPicker lang="ru"/>:<p>Для Forever соберите WoWSims по инструкции в README.</p>}</div>
  </>;
}
const root=createRoot(document.getElementById("root"));
fetch("/local/config").then(r=>r.json()).then(config=>root.render(<App config={config}/>))
  .catch(()=>root.render(<p>Не удалось подключиться к локальному процессу Vidarr.</p>));
