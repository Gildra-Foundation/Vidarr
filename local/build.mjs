import {build} from "esbuild";
import {resolve} from "node:path";


const shared = {logOverride:{"undefined-composes-from":"silent"},bundle:true,tsconfig:"apps/web/tsconfig.json",
  alias:{"@gildra/game-data":resolve("packages/game-data/src/index.ts")}};
export const buildUI=()=>build({...shared,entryPoints:["local/ui.tsx"],outfile:".artifacts/ui.js",
  alias:{...shared.alias,"@gildra/atlas-ui":resolve("packages/atlas-ui/src"),
    "next/image":"./local/image.tsx","next/navigation":"./local/browser.ts","next/link":"./local/link.tsx",
    "@/lib/arcana/store":"./local/browser.ts"},
  loader:{".module.css":"local-css"},external:["/brand/*","/images/*","/media/*","/assets/*"],define:{"process.env.NODE_ENV":'"production"'}});
export const buildRoutes=()=>build({...shared,entryPoints:["local/routes.ts"],outfile:".artifacts/routes.mjs",
  platform:"node",target:"node22",format:"esm",alias:{...shared.alias,"@/auth":"./local/session.ts",
    "next/server":"./local/session.ts","next/headers":"./local/session.ts","server-only":"./local/session.ts"},
  plugins:[{name:"local-inputs",setup(b){
    b.onResolve({filter:/\/auctionItemReference$/},()=>({path:resolve("local/references.ts")}));
    b.onResolve({filter:/\/(battleNetCharacters|battleNetCharacterDetails|auctionMarketProvider|auctionBrowserData)$/},
      args=>args.importer.endsWith("auctionMarketProvider.ts") ? undefined : {path:resolve("local/inputs.ts")});
  }}],external:["react"]});

await Promise.all([buildUI(),buildRoutes()]);
