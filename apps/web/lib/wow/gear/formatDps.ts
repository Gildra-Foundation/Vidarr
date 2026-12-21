import type {Lang} from "@/lib/i18n-paths";

// Keep the normal precision for ordinary values. A small non-zero gain or
// standard error must remain distinguishable from an exact zero.
export function formatDps(value:number, lang:Lang, decimals=2) {
  const magnitude=Math.abs(value);
  if(magnitude===0)return "0";
  if(magnitude<10**-decimals){
    return value.toLocaleString(lang,{
      maximumSignificantDigits:2,
      notation:magnitude<0.00001?"scientific":"standard",
    });
  }
  return value.toLocaleString(lang,{maximumFractionDigits:decimals});
}
